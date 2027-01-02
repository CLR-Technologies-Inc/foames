# Copyright 2026 CLR Technologies Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0

"""PQ load profiles, analysis and evidence, and the runner against a local stand-in server. No site.

python -m unittest foames.foames_validation.test_pq_load_logic
"""

import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar
from unittest import mock

from foames.foames_mes.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, verify
from foames.foames_validation import implicit as iv
from foames.foames_validation import pq_load as pl
from foames.foames_validation import pq_stress

START = datetime(2026, 12, 3, 12, 0, 0, tzinfo=timezone.utc)


class TestProfiles(unittest.TestCase):
	def test_named_profiles(self):
		p = pl.profile("smoke", 5)
		self.assertEqual((p["duration"], p["ramp"], p["users"], p["window"]), (150, 30, 2, 6))
		self.assertEqual(pl.profile("soak", 5)["window"], 60)
		self.assertEqual(pl.profile("load", 5, users=3)["users"], 3)
		for bad in ({"name": "nope", "rate": 5}, {"name": "smoke", "rate": 0}):
			with self.assertRaises(ValueError):
				pl.profile(bad["name"], bad["rate"])
		with self.assertRaises(ValueError):
			pl.profile("smoke", 5, ramp=200)

	def test_rate_and_schedule(self):
		p = pl.profile("stress", 10, duration=240, ramp=40)
		self.assertAlmostEqual(pl.rate_at(p, 20), 5.0)  # half way up the ramp
		self.assertEqual(pl.rate_at(p, 41), 10.0)
		self.assertEqual(pl.rate_at(p, 239), 30.0)  # the last step, 3x
		self.assertEqual(pl.rate_at(p, 240), 0.0)
		smoke = pl.profile("smoke", 4, duration=60, ramp=10)
		times = pl.schedule(smoke)
		# 4/s for 50 s plus the ramp's 20 events
		self.assertAlmostEqual(len(times), 220, delta=2)
		self.assertEqual(times, sorted(times))

	def test_percentile(self):
		self.assertIsNone(pl.percentile([], 95))
		self.assertEqual(pl.percentile([7], 95), 7)
		self.assertAlmostEqual(pl.percentile(list(range(1, 101)), 95), 95.05)


def synthetic(prof, latency=lambda t: 50.0, fail_every=0, read_ms=100.0):
	samples = []
	for i, t in enumerate(pl.schedule(prof)):
		ok = not (fail_every and i % fail_every == 0)
		samples.append({"t": t, "kind": "ingest", "ok": ok, "ms": latency(t), "n": 1})
	t = 0.0
	while t < prof["duration"]:
		samples.append({"t": t, "kind": "read", "ok": True, "ms": read_ms})
		samples.append({"t": t, "kind": "backlog", "value": 3})
		t += 2.0
	return samples


class TestAnalysis(unittest.TestCase):
	def test_windows_and_summary(self):
		p = pl.profile("load", 2, duration=250, ramp=50)
		s = synthetic(p, fail_every=50)
		wins = pl.windows(s, p["duration"], p["window"])
		self.assertEqual(len(wins), 25)
		self.assertAlmostEqual(wins[10]["ingest_rate"], 2.0 * 49 / 50, delta=0.1)  # 1 in 50 failed
		self.assertEqual(wins[0]["read_p95_ms"], 100.0)
		total = pl.summary(s, p)
		self.assertEqual(total["errors"], sum(1 for x in s if x.get("kind") == "ingest" and not x["ok"]))
		self.assertAlmostEqual(total["ingest_p95_ms"], 50.0)
		self.assertEqual(total["backlog_max"], 3)

	def test_evidence_passes_through_implicit_validation(self):
		p = pl.profile("load", 2, duration=250, ramp=50)
		wins = pl.windows(synthetic(p), p["duration"], p["window"])
		data = pl.dataset("run-1", START, p, wins)
		definition = iv.validate_definition(pl.definition(p))
		bundle = iv.evaluate(
			definition, data, {"harness": "test"}, START + timedelta(hours=1), "rev-1", "Integration"
		)
		by_key = {r["key"]: r["outcome"] for r in bundle["checks"]}
		self.assertEqual(by_key["ingest-latency"], iv.PASS)
		self.assertEqual(by_key["ingest-throughput"], iv.PASS)
		self.assertEqual(by_key["visibility-lag"], iv.INDETERMINATE)  # not sampled; a warning only
		self.assertEqual(bundle["outcome"], iv.PASS)

	def test_read_only_run_is_judged_on_reads(self):
		p = pl.profile("load", 2, duration=250, ramp=50)
		reads = [x for x in synthetic(p) if x.get("kind") != "ingest"]
		wins = pl.windows(reads, p["duration"], p["window"])
		definition = iv.validate_definition(pl.definition(p, ingest=False))
		keys = {c["key"] for c in definition["checks"]}
		self.assertNotIn("ingest-latency", keys)
		self.assertNotIn("ingest-throughput", keys)
		bundle = iv.evaluate(
			definition, pl.dataset("run-ro", START, p, wins), None, START + timedelta(hours=1)
		)
		self.assertEqual(bundle["outcome"], iv.PASS)

	def test_slow_ingest_fails(self):
		p = pl.profile("load", 2, duration=250, ramp=50)
		wins = pl.windows(synthetic(p, latency=lambda t: 50 if t < 200 else 1500), p["duration"], p["window"])
		bundle = iv.evaluate(
			iv.validate_definition(pl.definition(p)),
			pl.dataset("run-2", START, p, wins),
			None,
			START + timedelta(hours=1),
		)
		self.assertEqual(bundle["outcome"], iv.FAIL)
		self.assertEqual(pl.first_breach(wins)["figure"], "ingest_p95_ms")

	def test_soak_drift_fails_control(self):
		p = pl.profile("soak", 1, duration=1800, ramp=60)
		wins = pl.windows(synthetic(p, latency=lambda t: 50 + t / 10), p["duration"], p["window"])
		bundle = iv.evaluate(
			iv.validate_definition(pl.definition(p, {"ingest_p95_ms": 10000})),
			pl.dataset("run-3", START, p, wins),
			None,
			START + timedelta(hours=1),
		)
		by_key = {r["key"]: r["outcome"] for r in bundle["checks"]}
		self.assertEqual(by_key["ingest-latency"], iv.PASS)
		self.assertEqual(by_key["ingest-latency-stable"], iv.FAIL)

	def test_unknown_limit_refused(self):
		with self.assertRaises(ValueError):
			pl.definition(pl.profile("smoke", 1), {"p99": 5})


SECRET = "s3cret"


class FakeSite(BaseHTTPRequestHandler):
	events: ClassVar[list] = []

	@staticmethod
	def log_message(*args):
		pass  # silence request logging in tests

	def reply(self, payload, status=200):
		body = json.dumps(payload).encode()
		self.send_response(status)
		self.send_header("Content-Type", "application/json")
		self.send_header("Content-Length", str(len(body)))
		self.end_headers()
		self.wfile.write(body)

	def do_POST(self):
		body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
		if self.path == pq_stress.INGEST_PATH:
			if not verify(
				SECRET, self.headers.get(TIMESTAMP_HEADER), body, self.headers.get(SIGNATURE_HEADER)
			):
				return self.reply({}, 401)
			events = json.loads(body)["events"]
			FakeSite.events.extend(events)
			return self.reply({"message": {"accepted": [e["id"] for e in events], "rejected": []}})
		if self.path == pq_stress.RUN_PATH:
			if self.headers.get("Authorization") != "token k:s":
				return self.reply({}, 403)
			data = json.loads(body)
			definition = iv.validate_definition(data["definition"])
			bundle = iv.evaluate(
				definition, data["dataset"], data["configuration"], datetime.now(timezone.utc)
			)
			return self.reply({"message": {"name": "IVR-0001", **bundle}})
		self.reply({}, 404)

	def do_GET(self):
		if "Outbox" in self.path:
			return self.reply({}, 404)
		if "event_key" in self.path:
			return self.reply({"message": 1})
		self.reply({"message": 0})


class TestRunner(unittest.TestCase):
	def test_guards(self):
		with self.assertRaises(pq_stress.Refused):
			pq_stress.check_target("https://plant.example", "other.example", "Integration")
		with self.assertRaises(pq_stress.Refused):
			pq_stress.check_target("http://plant.example", "plant.example", "Integration")
		with self.assertRaises(pq_stress.Refused):
			pq_stress.check_target("https://plant.example", "plant.example", "Production")
		self.assertEqual(
			pq_stress.check_target("http://localhost:8000", "localhost", "Integration"),
			"http://localhost:8000",
		)

	def test_result_file_is_a_name_in_the_working_directory(self):
		self.assertEqual(pq_stress.check_out("pq-result.json"), os.path.join(os.getcwd(), "pq-result.json"))
		for bad in ("/etc/passwd.json", "../outside.json", "sub/r.json", "result.txt", ".json", ""):
			with self.assertRaises(pq_stress.Refused):
				pq_stress.check_out(bad)

	def test_smoke_run_against_a_stand_in(self):
		server = ThreadingHTTPServer(("127.0.0.1", 0), FakeSite)
		threading.Thread(target=server.serve_forever, daemon=True).start()
		self.addCleanup(server.server_close)
		self.addCleanup(server.shutdown)
		port = server.server_address[1]
		work = tempfile.mkdtemp()
		self.addCleanup(os.chdir, os.getcwd())
		os.chdir(work)
		out = os.path.join(work, "r.json")
		env = {"FOAMES_API_KEY": "k", "FOAMES_API_SECRET": "s", "FOAMES_WEBHOOK_SECRET": SECRET}
		with mock.patch.dict(os.environ, env):
			code = pq_stress.main(
				[
					"--site", f"http://127.0.0.1:{port}", "--confirm-host", "127.0.0.1",
					"--profile", "smoke", "--duration", "6", "--ramp", "1", "--base-rate", "10",
					"--users", "2", "--think", "0.2", "--observe-every", "1", "--ingest",
					"--out", "r.json", "--post-run", "--revision", "test-rev",
				]
			)  # fmt: skip
		with open(out) as fh:
			result = json.load(fh)
		self.assertEqual(result["summary"]["errors"], 0)
		self.assertGreater(result["summary"]["accepted_events"], 40)
		self.assertTrue(any(e["name"] == pq_stress.PROBE_MEASUREMENT for e in FakeSite.events))
		self.assertEqual(result["implicit_validation_run"], "IVR-0001")
		self.assertIn(result["outcome"], (iv.PASS, iv.INDETERMINATE, iv.FAIL))
		self.assertEqual(code, 0 if result["outcome"] == iv.PASS else 1)

	def test_exit_status_follows_the_outcome(self):
		self.assertEqual(pq_stress.exit_status({"outcome": iv.PASS}), 0)
		for outcome in (iv.FAIL, iv.INDETERMINATE, None):
			self.assertEqual(pq_stress.exit_status({"outcome": outcome}), 1)

	def test_run_without_posting_exits_1_when_limits_fail(self):
		server = ThreadingHTTPServer(("127.0.0.1", 0), FakeSite)
		threading.Thread(target=server.serve_forever, daemon=True).start()
		self.addCleanup(server.server_close)
		self.addCleanup(server.shutdown)
		port = server.server_address[1]
		work = tempfile.mkdtemp()
		self.addCleanup(os.chdir, os.getcwd())
		os.chdir(work)
		env = {"FOAMES_API_KEY": "k", "FOAMES_API_SECRET": "s"}
		with mock.patch.dict(os.environ, env):
			code = pq_stress.main(
				[
					"--site", f"http://127.0.0.1:{port}", "--confirm-host", "127.0.0.1",
					"--profile", "smoke", "--duration", "3", "--ramp", "1", "--base-rate", "10",
					"--users", "2", "--think", "0.1", "--observe-every", "1",
					"--limits", json.dumps({"read_p95_ms": 0.000001}), "--out", "r.json",
				]
			)  # fmt: skip
		with open(os.path.join(work, "r.json")) as fh:
			result = json.load(fh)
		self.assertEqual(result["local_outcome"], iv.FAIL)
		self.assertEqual(result["local_checks"]["read-latency"], iv.FAIL)
		self.assertNotIn("implicit_validation_run", result)
		self.assertEqual(code, 1)


if __name__ == "__main__":
	unittest.main()
