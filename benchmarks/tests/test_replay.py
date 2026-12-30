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

"""Independent golden replays, planted regressions and actual offline CLI execution."""

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from unittest import mock

from foames_bench import replay
from foames_bench.paths import BENCH_ROOT


class TestReplay(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.root = BENCH_ROOT.parent
		cls.specs = replay.load_scenarios()
		cls.specs_by_id = {spec["id"]: spec for spec in cls.specs}
		cls.components = replay.load_components(cls.root)

	def spec(self, identifier):
		return copy.deepcopy(self.specs_by_id[identifier])

	def test_all_golden_scenarios_pass(self):
		for spec in self.specs:
			with self.subTest(scenario=spec["id"]):
				result = replay.verify_scenario(spec, self.components)
				self.assertTrue(result["passed"], result)
				self.assertTrue(result["checks"])
				self.assertIsNone(result["error"])

	def test_evidence_is_reproducible_and_hashes_the_components(self):
		first = replay.evidence(self.specs, self.root)
		self.assertEqual(first, replay.evidence(self.specs, self.root))
		self.assertTrue(first["passed"])
		self.assertEqual(len(first["source"]["component_sha256"]), 4)
		self.assertTrue(all(len(x) == 64 for x in first["source"]["component_sha256"].values()))
		self.assertEqual(len(first["source"]["runner_sha256"]), 64)

	def test_component_without_source_file_is_refused(self):
		for present in (False, True):
			module = ModuleType("source_less_component")
			if present:
				module.__file__ = None
			with (
				self.subTest(file_attribute_present=present),
				mock.patch.object(replay.importlib, "import_module", return_value=module),
				self.assertRaisesRegex(replay.ReplayInputError, "has no source file"),
			):
				replay.load_components(self.root)

	def test_missing_git_keeps_the_offline_evidence(self):
		with mock.patch.object(replay.shutil, "which", return_value=None):
			report = replay.evidence(self.specs, self.root)
		self.assertTrue(report["passed"])
		self.assertIsNone(report["source"]["commit"])
		self.assertEqual(len(report["source"]["component_sha256"]), 4)

	def test_catches_phantom_output_from_reset(self):
		counter = self.components["counters"]
		real = counter.counter_delta
		with mock.patch.object(
			counter,
			"counter_delta",
			side_effect=lambda p, c, r: c if p is not None and c < p else real(p, c, r),
		):
			result = replay.verify_scenario(self.spec("counter-reset"), self.components)
		self.assertFalse(result["passed"])
		self.assertTrue(any(c["id"] == "totals/good" and not c["passed"] for c in result["checks"]))

	def test_catches_first_reading_counted_as_production(self):
		counter = self.components["counters"]
		real = counter.counter_delta
		with mock.patch.object(
			counter, "counter_delta", side_effect=lambda p, c, r: c if p is None else real(p, c, r)
		):
			self.assertFalse(replay.verify_scenario(self.spec("counter-reset"), self.components)["passed"])

	def test_catches_ignored_configured_rollover(self):
		counter = self.components["counters"]
		real = counter.counter_delta
		with mock.patch.object(counter, "counter_delta", side_effect=lambda p, c, _r: real(p, c, None)):
			self.assertFalse(
				replay.verify_scenario(self.spec("configured-rollover"), self.components)["passed"]
			)

	def test_catches_unknown_time_credited_as_running(self):
		oee = self.components["oee"]
		real = oee.ledger_from_states

		def broken(intervals, planned):
			return real([(n, "Running" if s == "Unknown" else s, p) for n, s, p in intervals], planned)

		with mock.patch.object(oee, "ledger_from_states", side_effect=broken):
			self.assertFalse(
				replay.verify_scenario(self.spec("outage-heartbeat-recovery"), self.components)["passed"]
			)

	def test_catches_a_watchdog_deadline_that_is_never_reached(self):
		with mock.patch.object(
			replay, "timedelta", side_effect=lambda **kw: timedelta(minutes=kw["minutes"] * 1000)
		):
			self.assertFalse(
				replay.verify_scenario(self.spec("unknown-until-state"), self.components)["passed"]
			)

	def test_catches_signature_verifier_accepting_invalid_requests(self):
		with mock.patch.object(self.components["signing"], "verify", return_value=True):
			self.assertFalse(replay.verify_scenario(self.spec("wire-validation"), self.components)["passed"])

	def test_sender_is_independent_of_the_receiver_signer(self):
		with mock.patch.object(self.components["signing"], "sign", return_value="incorrect"):
			self.assertFalse(replay.verify_scenario(self.spec("wire-validation"), self.components)["passed"])

	def test_catches_normalizer_accepting_unknown_states(self):
		mapping = self.components["mapping"]
		real = mapping.normalise_state
		with mock.patch.object(
			mapping,
			"normalise_state",
			side_effect=lambda value: "Running" if value == "levitate" else real(value),
		):
			self.assertFalse(replay.verify_scenario(self.spec("wire-validation"), self.components)["passed"])

	def test_offset_timestamps_mean_the_same_instant(self):
		spec = self.spec("outage-heartbeat-recovery")
		zone = timezone(timedelta(hours=2))
		for arrival in spec["arrivals"]:
			for obj, key in ((arrival, "received_at"), (arrival["event"], "timestamp")):
				obj[key] = (
					datetime.fromisoformat(obj[key].replace("Z", "+00:00")).astimezone(zone).isoformat()
				)
		self.assertTrue(replay.verify_scenario(spec, self.components)["passed"])

	def test_subsecond_deadlines_are_not_truncated(self):
		spec = self.spec("empty-window")
		spec["window"]["end"] = "2026-01-01T00:10:00Z"
		spec["stale_after_minutes"] = 5
		spec["arrivals"] = [
			{
				"received_at": "2026-01-01T00:00:00.500000Z",
				"event": {
					"id": "run",
					"machine": "line-1",
					"type": "State",
					"state": "run",
					"timestamp": "2026-01-01T00:00:00.500000Z",
				},
			}
		]
		spec["expected"].update(
			outcomes=["accepted"], deltas=[None], watchdog_events=["2026-01-01T00:05:00.500000Z"]
		)
		spec["expected"]["ledger"].update(planned_minutes=10, run_minutes=5, unknown_minutes=5)
		spec["expected"]["oee"]["availability"] = 0.5
		result = replay.verify_scenario(spec, self.components)
		self.assertTrue(result["passed"], result)
		self.assertEqual(result["observed"]["trace"][0]["source_timestamp"], "2026-01-01T00:00:00.500000Z")

	def test_error_is_reported_instead_of_skipping_a_scenario(self):
		with mock.patch.object(
			self.components["counters"], "counter_delta", side_effect=RuntimeError("planted failure")
		):
			result = replay.verify_scenario(self.spec("counter-reset"), self.components)
		self.assertFalse(result["passed"])
		self.assertIn("planted failure", result["error"])
		self.assertIsNone(result["observed"])

	def test_nonfinite_result_is_a_structured_failure(self):
		with mock.patch.object(self.components["counters"], "counter_delta", return_value=float("nan")):
			result = replay.verify_scenario(self.spec("counter-reset"), self.components)
		self.assertFalse(result["passed"])
		self.assertIsNone(result["observed"])
		json.dumps(result, allow_nan=False)

	def test_reception_order_is_not_sorted_away(self):
		spec = self.spec("late-duplicates")
		spec["arrivals"].reverse()
		with self.assertRaisesRegex(replay.ReplayInputError, "nondecreasing"):
			replay.validate_scenario(spec)

	def test_cannot_silently_test_a_different_checkout(self):
		with (
			tempfile.TemporaryDirectory() as folder,
			self.assertRaisesRegex(replay.ReplayInputError, "another checkout"),
		):
			replay.load_components(Path(folder))

	def test_expected_fields_and_types_are_validated(self):
		for mutate in (
			lambda s: s["expected"]["ledger"].update(run_mniutes=10),
			lambda s: s["expected"]["outcomes"].__setitem__(0, []),
			lambda s: s["arrivals"][0].update(signature={}),
			lambda s: s["expected"].update(deltas=[]),
			lambda s: s.update(stale_after_minutes=float("inf")),
			lambda s: s.update(stale_after_minutes=10**400),
			lambda s: s["arrivals"][0]["event"].pop("timestamp"),
		):
			spec = self.spec("counter-reset")
			mutate(spec)
			with self.subTest(spec=spec), self.assertRaises(replay.ReplayInputError):
				replay.validate_scenario(spec)


class TestReplayCLI(unittest.TestCase):
	@staticmethod
	def run_cli(*args):
		return subprocess.run(
			[sys.executable, "-m", "foames_bench", "replay", *args],
			cwd=BENCH_ROOT,
			capture_output=True,
			text=True,
			check=False,
			env={**os.environ, "FOAMES_REPO": str(BENCH_ROOT.parent)},
		)

	def test_actual_command_writes_json_and_markdown(self):
		with tempfile.TemporaryDirectory() as folder:
			result = self.run_cli("verify", "--out", folder)
			self.assertEqual(result.returncode, 0, result.stderr)
			report = json.loads((Path(folder) / "fault-replay.json").read_text(encoding="utf-8"))
			self.assertTrue(report["passed"])
			self.assertEqual(len(report["results"]), len(replay.load_scenarios()))
			self.assertIn("Evidence limits", (Path(folder) / "fault-replay.md").read_text(encoding="utf-8"))

	def test_selected_scenario_and_list(self):
		listed = self.run_cli("list")
		self.assertEqual(listed.returncode, 0, listed.stderr)
		self.assertIn("counter-reset:", listed.stdout)
		with tempfile.TemporaryDirectory() as folder:
			result = self.run_cli("verify", "--scenarios", "counter-reset", "--out", folder)
			self.assertEqual(result.returncode, 0, result.stderr)
			report = json.loads((Path(folder) / "fault-replay.json").read_text(encoding="utf-8"))
			self.assertEqual([x["scenario"] for x in report["results"]], ["counter-reset"])

	def test_wrong_golden_value_fails_and_keeps_evidence(self):
		with tempfile.TemporaryDirectory() as folder:
			path = Path(folder)
			spec = copy.deepcopy(replay.load_scenarios()[0])
			spec["expected"]["totals"]["good"] = 999
			fixture = path / "scenario.json"
			fixture.write_text(json.dumps({"schema_version": 1, "scenarios": [spec]}), encoding="utf-8")
			result = self.run_cli("verify", "--scenario-file", str(fixture), "--out", str(path / "report"))
			self.assertEqual(result.returncode, 1, result.stderr)
			report = json.loads((path / "report/fault-replay.json").read_text(encoding="utf-8"))
			self.assertFalse(report["passed"])
			self.assertIn("totals/good", result.stdout)

	def test_invalid_input_fails_without_a_traceback(self):
		result = self.run_cli("verify", "--scenarios", "unknown-id")
		self.assertEqual(result.returncode, 2)
		self.assertNotIn("Traceback", result.stderr)
		with tempfile.TemporaryDirectory() as folder:
			result = self.run_cli("verify", "--repo", folder)
			self.assertEqual(result.returncode, 2)
			self.assertNotIn("Traceback", result.stderr)
			path = Path(folder) / "invalid.json"
			for contents in (
				'{"schema_version": 1, "scenarios": []}',
				'{"schema_version": NaN, "scenarios": []}',
			):
				path.write_text(contents, encoding="utf-8")
				result = self.run_cli("verify", "--scenario-file", str(path))
				self.assertEqual(result.returncode, 2)
				self.assertNotIn("Traceback", result.stderr)

	@staticmethod
	def test_command_needs_no_frappe_or_network():
		code = """
import builtins, socket
real_import = builtins.__import__
def offline_import(name, *args, **kwargs):
    if name == 'frappe' or name.startswith('frappe.'):
        raise AssertionError('Frappe import attempted')
    return real_import(name, *args, **kwargs)
def no_network(*args, **kwargs):
    raise AssertionError('socket attempted')
class OfflineSocket(socket.socket):
    def __new__(cls, *args, **kwargs):
        raise AssertionError('socket attempted')
builtins.__import__ = offline_import
socket.socket = OfflineSocket
socket.create_connection = no_network
from foames_bench.cli import main
raise SystemExit(main(['replay', 'verify']))
"""
		result = subprocess.run(
			[sys.executable, "-c", code],
			cwd=BENCH_ROOT,
			capture_output=True,
			text=True,
			check=False,
			env={**os.environ, "FOAMES_REPO": str(BENCH_ROOT.parent)},
		)
		self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
	unittest.main()
