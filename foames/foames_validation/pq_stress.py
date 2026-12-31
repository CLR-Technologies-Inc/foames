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

"""PQ load, stress and soak runner for a FoaMES test site. Standard library only; no Frappe.

    python -m foames.foames_validation.pq_stress --site http://localhost:8000 \\
        --confirm-host localhost --profile smoke --base-rate 5 --out pq-smoke.json

By default the runner only reads: concurrent users call read endpoints and an observer samples the
outbox backlogs. `--ingest` adds signed machine-event ingest (it writes Machine Events to the site,
for the probe machine only), and `--post-run` stores the result as an Implicit Validation Run that a
PQ execution cites by its ID. Point it at a test or staging site, never at production: it refuses a
URL whose host differs from `--confirm-host`, plain HTTP to anything but localhost, and the
Production environment.

Credentials come from the environment: FOAMES_API_KEY and FOAMES_API_SECRET (a user with read
access and, for `--post-run`, an implicit-validation initiator role), FOAMES_WEBHOOK_SECRET for
`--ingest`. `pq_stress_setup.prepare` makes all three on a bench test site.

The runner evaluates every run against the acceptance limits locally and exits 0 only when the run
passes; Fail or Indeterminate exits 1. With `--post-run` the outcome the site stores decides, and a
run the site did not store exits 1. A stress run steps past the expected peak on purpose, so it
usually exits 1: its `first_breach` shows where the limits were crossed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from foames.foames_mes.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, sign
from foames.foames_validation import implicit, pq_load

INGEST_PATH = "/api/method/foames.foames_mes.api.ingest_machine_events"
RUN_PATH = "/api/method/foames.foames_validation.implicit_api.run_implicit_validation"
DEFAULT_READS = (
	"/api/method/frappe.client.get_count?doctype=Machine%20Event",
	"/api/resource/Machine?limit_page_length=20",
	"/api/method/foames.foames_validation.api.get_qualification_status",
)
OUTBOXES = ("MES Outbox", "ERPNext Outbox", "Insights Hub Outbox")
PENDING = ("Queued", "Sending", "Retry", "Unknown")
PROBE_MEASUREMENT = "pq_stress_probe"
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


class Refused(SystemExit):
	pass


def check_out(name: str) -> str:
	"""The result file: a plain .json file name, written in the working directory. A path is refused
	so a mistyped or generated --out cannot overwrite a file elsewhere; cd to choose the folder."""
	base = os.path.basename(name or "")
	if base != name or not base.lower().endswith(".json") or base.startswith("."):
		raise Refused(f"--out must be a .json file name with no folder, not {name!r}")
	full = os.path.join(os.getcwd(), base)
	if os.path.islink(full):
		raise Refused(f"--out must not be a symbolic link: {name!r}")
	return full


def check_target(site: str, confirm_host: str, environment: str) -> str:
	"""The base URL, after the guards against hitting the wrong site."""
	url = urllib.parse.urlsplit(site)
	if url.scheme not in ("http", "https") or not url.hostname:
		raise Refused(f"--site must be an http(s) URL, not {site!r}")
	if url.hostname != (confirm_host or "").strip().lower():
		raise Refused(f"--confirm-host must name the site's host ({url.hostname}) to run against it")
	if url.scheme == "http" and url.hostname not in LOCAL_HOSTS:
		raise Refused("plain HTTP is only allowed to localhost; use https for any other host")
	if environment == "Production":
		raise Refused(
			"a load test result is never Production evidence; use Integration or Production Candidate"
		)
	return f"{url.scheme}://{url.netloc}"


class Client:
	def __init__(self, base: str, api_key: str | None, api_secret: str | None, timeout: float = 30.0):
		parts = urllib.parse.urlsplit(base or "")
		if parts.scheme not in ("http", "https") or not parts.hostname:
			raise Refused(f"the site must be an http(s) URL, not {base!r}")
		self.base, self.timeout = base, timeout
		self.auth = f"token {api_key}:{api_secret}" if api_key and api_secret else None

	def request(
		self, method: str, path: str, body: bytes | None = None, headers: dict | None = None, auth=True
	):
		"""(ok, status, latency_ms, parsed JSON or None)."""
		req = urllib.request.Request(self.base + path, data=body, method=method)
		req.add_header("Accept", "application/json")
		if body is not None:
			req.add_header("Content-Type", "application/json")
		if auth and self.auth:
			req.add_header("Authorization", self.auth)
		for k, v in (headers or {}).items():
			req.add_header(k, v)
		start = time.perf_counter()
		try:
			with (
				urllib.request.urlopen(  # skipcq: BAN-B310 -- __init__ allows only http(s) base URLs with a host
					req, timeout=self.timeout
				) as resp
			):
				raw = resp.read()
				status = resp.status
		except urllib.error.HTTPError as e:
			return False, e.code, (time.perf_counter() - start) * 1000, None
		except OSError:  # URLError and TimeoutError are both OSError
			return False, 0, (time.perf_counter() - start) * 1000, None
		ms = (time.perf_counter() - start) * 1000
		try:
			data = json.loads(raw or b"null")
		except ValueError:
			data = None
		return 200 <= status < 300, status, ms, data


class Recorder:
	def __init__(self, t0: float):
		self.t0, self.lock = t0, threading.Lock()
		self.samples: list[dict] = []

	def add(self, **sample):
		sample.setdefault("t", time.monotonic() - self.t0)
		with self.lock:
			self.samples.append(sample)


def event(source_id: str, value: float, event_id: str) -> dict:
	return {
		"machine": source_id,
		"type": "Measurement",
		"name": PROBE_MEASUREMENT,
		"value": value,
		"id": event_id,
		"timestamp": datetime.now(timezone.utc).isoformat(),
	}


def post_signed(client: Client, secret: str, events: list[dict]):
	body = json.dumps({"events": events}).encode()
	ts = int(time.time())
	headers = {TIMESTAMP_HEADER: str(ts), SIGNATURE_HEADER: sign(secret, ts, body)}
	ok, status, ms, data = client.request("POST", INGEST_PATH, body, headers, auth=False)
	accepted = len(((data or {}).get("message") or {}).get("accepted") or []) if ok else 0
	return ok and accepted == len(events), status, ms


def run_ingest(client, secret, source_id, prof, batch, rec, stop, run_tag):
	times = pq_load.schedule(prof)
	batches = [times[i : i + batch] for i in range(0, len(times), batch)]
	with ThreadPoolExecutor(max_workers=32) as pool:
		for seq, group in enumerate(batches):
			due = rec.t0 + group[-1]
			while not stop.is_set() and time.monotonic() < due:
				time.sleep(min(0.05, max(0.0, due - time.monotonic())))
			if stop.is_set():
				return
			events = [event(source_id, float(seq % 100), f"{run_tag}-{seq}-{i}") for i in range(len(group))]

			def send(events=events):
				t = time.monotonic() - rec.t0
				ok, status, ms = post_signed(client, secret, events)
				rec.add(t=t, kind="ingest", ok=ok, status=status, ms=ms, n=len(events))

			pool.submit(send)


def run_reader(client, paths, think, rec, stop, index):
	i = index
	while not stop.is_set():
		path = paths[i % len(paths)]
		i += 1
		t = time.monotonic() - rec.t0
		ok, status, ms, _ = client.request("GET", path)
		rec.add(t=t, kind="read", ok=ok, status=status, ms=ms, path=path.split("?")[0])
		stop.wait(think)


def run_observer(client, secret, source_id, interval, rec, stop, run_tag):
	present = list(OUTBOXES)
	probe = 0
	while not stop.wait(interval):
		total = 0
		for doctype in list(present):
			q = urllib.parse.urlencode(
				{"doctype": doctype, "filters": json.dumps([["status", "in", list(PENDING)]])}
			)
			ok, status, _ms, data = client.request("GET", f"/api/method/frappe.client.get_count?{q}")
			if ok:
				total += int((data or {}).get("message") or 0)
			elif status in (403, 404, 417):
				present.remove(doctype)  # not installed or not readable: stop asking
		rec.add(kind="backlog", value=total)
		if secret and source_id:
			probe += 1
			key = f"{run_tag}-probe-{probe}"
			sent = time.monotonic()
			ok, _status, _ms = post_signed(client, secret, [event(source_id, 0.0, key)])
			if not ok:
				continue
			q = urllib.parse.urlencode(
				{"doctype": "Machine Event", "filters": json.dumps([["event_key", "=", key]])}
			)
			while not stop.is_set() and time.monotonic() - sent < 30:
				ok, _s, _m, data = client.request("GET", f"/api/method/frappe.client.get_count?{q}")
				if ok and int((data or {}).get("message") or 0):
					rec.add(kind="visibility", ms=(time.monotonic() - sent) * 1000)
					break
				time.sleep(0.2)


def parse_args(argv=None):
	p = argparse.ArgumentParser(prog="pq_stress", description=__doc__.split("\n\n")[0])
	p.add_argument("--site", required=True, help="base URL of a test or staging site")
	p.add_argument("--confirm-host", required=True, help="the site's host name, typed again")
	p.add_argument("--profile", choices=sorted(pq_load.PROFILES), default="smoke")
	p.add_argument("--base-rate", type=float, default=5.0, help="expected peak ingest, events per second")
	p.add_argument("--duration", type=float, help="seconds; overrides the profile")
	p.add_argument("--ramp", type=float, help="seconds; overrides the profile")
	p.add_argument("--users", type=int, help="concurrent read users; overrides the profile")
	p.add_argument("--think", type=float, default=1.0, help="seconds between a read user's requests")
	p.add_argument("--batch", type=int, default=1, help="events per ingest request")
	p.add_argument("--read-path", action="append", help="a read endpoint path (repeatable)")
	p.add_argument("--observe-every", type=float, default=10.0, help="seconds between backlog samples")
	p.add_argument("--ingest", action="store_true", help="also post signed machine events (writes)")
	p.add_argument("--source-id", default="pq-stress-probe", help="source id of the probe machine")
	p.add_argument("--limits", help="JSON object overriding the acceptance limits")
	p.add_argument("--out", default="pq-stress-result.json")
	p.add_argument("--post-run", action="store_true", help="store the result as an Implicit Validation Run")
	p.add_argument(
		"--environment", default="Integration", choices=("Sandbox", "Integration", "Production Candidate")
	)
	p.add_argument("--revision", help="configuration revision the evidence is for (needed with --post-run)")
	return p.parse_args(argv)


def main(argv=None) -> int:
	args = parse_args(argv)
	base = check_target(args.site, args.confirm_host, args.environment)
	out = check_out(args.out)
	if args.batch < 1:
		raise Refused("--batch must be at least 1")
	if args.post_run and not (args.revision or "").strip():
		raise Refused("--post-run needs --revision: the configuration revision the evidence is for")
	limits = json.loads(args.limits) if args.limits else None
	prof = pq_load.profile(
		args.profile, args.base_rate, duration=args.duration, ramp=args.ramp, users=args.users
	)
	definition = pq_load.definition(prof, limits, ingest=args.ingest)
	secret = os.environ.get("FOAMES_WEBHOOK_SECRET") if args.ingest else None
	if args.ingest and not secret:
		raise Refused("--ingest needs FOAMES_WEBHOOK_SECRET")
	client = Client(base, os.environ.get("FOAMES_API_KEY"), os.environ.get("FOAMES_API_SECRET"))
	run_tag = f"pq-{prof['name']}-{uuid.uuid4().hex[:8]}"
	started = datetime.now(timezone.utc)
	rec = Recorder(time.monotonic())
	stop = threading.Event()
	threads = [
		threading.Thread(
			target=run_reader,
			args=(client, args.read_path or list(DEFAULT_READS), args.think, rec, stop, i),
			daemon=True,
		)
		for i in range(prof["users"])
	]
	threads.append(
		threading.Thread(
			target=run_observer,
			args=(
				client,
				secret,
				args.source_id if args.ingest else None,
				args.observe_every,
				rec,
				stop,
				run_tag,
			),
			daemon=True,
		)
	)
	if args.ingest:
		threads.append(
			threading.Thread(
				target=run_ingest,
				args=(client, secret, args.source_id, prof, args.batch, rec, stop, run_tag),
				daemon=True,
			)
		)
	sys.stderr.write(f"{run_tag}: {prof['name']} for {prof['duration']:.0f} s against {base}\n")
	for t in threads:
		t.start()
	try:
		stop.wait(prof["duration"])
	except KeyboardInterrupt:
		sys.stderr.write("interrupted: analysing what was collected\n")
	stop.set()
	for t in threads:
		t.join(timeout=35)
	samples = list(rec.samples)
	wins = pq_load.windows(samples, prof["duration"], prof["window"])
	dataset = pq_load.dataset(run_tag, started, prof, wins)
	result: dict[str, Any] = {
		"run_tag": run_tag,
		"site": base,
		"started": started.isoformat(),
		"profile": prof,
		"summary": pq_load.summary(samples, prof),
		"first_breach": pq_load.first_breach(wins, limits),
		"windows": wins,
		"definition": definition,
		"dataset": dataset,
	}
	# The run is judged locally against the same definition the site would use, so the exit status
	# reflects the acceptance limits with or without --post-run. A stored run's outcome, when there
	# is one, is the record of evidence and takes precedence.
	local = implicit.evaluate(
		definition,
		dataset,
		None,
		datetime.now(timezone.utc),
		(args.revision or "").strip(),
		args.environment,
	)
	result["local_outcome"] = local["outcome"]
	result["local_checks"] = {c["key"]: c["outcome"] for c in local["checks"]}
	result["outcome"] = local["outcome"]
	if args.post_run:
		body = json.dumps(
			{
				"definition": definition,
				"configuration_revision": args.revision.strip(),
				"environment": args.environment,
				"trigger": "On Demand",
				"dataset": result["dataset"],
				"configuration": {"harness": "foames pq_stress", "profile": prof, "batch": args.batch},
			}
		).encode()
		ok, status, _ms, data = client.request("POST", RUN_PATH, body)
		message = (data or {}).get("message") or {}
		result["implicit_validation_run"] = message.get("name") if ok else None
		result["outcome"] = message.get("outcome") if ok else None
		if not ok:
			sys.stderr.write(f"storing the run failed with HTTP {status}\n")
	with open(out, "w", encoding="utf-8") as fh:  # nosemgrep
		json.dump(result, fh, indent=1, default=str)
	s = result["summary"]
	sys.stdout.write(
		json.dumps(
			{
				k: s.get(k)
				for k in (
					"requests",
					"errors",
					"error_rate_pct",
					"ingest_p95_ms",
					"read_p95_ms",
					"throughput_ratio",
				)
			}
			| {
				"run": result.get("implicit_validation_run"),
				"outcome": result.get("outcome"),
				"out": args.out,
			},
			default=str,
		)
		+ "\n"
	)
	return exit_status(result)


def exit_status(result: dict) -> int:
	"""0 only when the run passed its acceptance limits; 1 for Fail, Indeterminate, or a stored run
	the site did not confirm. Scripts and CI read this, so a run that missed its limits never looks
	like a success."""
	return 0 if result.get("outcome") == implicit.PASS else 1


if __name__ == "__main__":
	sys.exit(main())
