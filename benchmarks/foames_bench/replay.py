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

"""Offline fault replays of FoaMES pure functions, with a documented in-memory event model.

This command never imports Frappe, opens a socket or posts an event. Golden expectations are
supplied by the scenario author rather than calculated by the FoaMES functions under test.
"""

from __future__ import annotations

import hashlib
import hmac
import importlib
import json
import math
import shutil
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from typing import NoReturn

from .mfgdata import Check
from .paths import DATA_DIR, repo_root

SCENARIOS = DATA_DIR / "replay" / "scenarios.json"
LEDGER_FIELDS = {
	"planned_minutes",
	"run_minutes",
	"planned_downtime_minutes",
	"unplanned_downtime_minutes",
	"idle_minutes",
	"setup_minutes",
	"unknown_minutes",
}
OEE_FIELDS = {"availability", "performance", "quality", "oee"}
OUTCOMES = {"accepted", "duplicate", "signature-rejected", "event-rejected"}
# Public fixture material, deliberately not a site credential. The sender below uses the stdlib
# directly, independently of FoaMES's sign() implementation, to exercise the receiver's verify().
TEST_KEY = "foames-offline-replay-public-test-key"
LIMITS = [
	"Synthetic fixtures; the expected values are the scenario author's acceptance criteria.",
	"Calls the real pure normalizer, signature verifier, counter arithmetic and OEE functions.",
	"Arrival ordering, duplicate IDs and watchdog execution use an in-memory model, not Frappe.",
	"No database, scheduler, Downtime Record overlay, write gate, ERP or equipment was exercised.",
	"All minutes in the scenario window are planned; timestamps are interpreted in UTC.",
]


class ReplayInputError(ValueError):
	"""The scenario cannot produce deterministic, meaningful evidence."""


def _time(value) -> datetime:
	if not isinstance(value, str):
		raise ReplayInputError("timestamps must be explicit ISO 8601 strings")
	try:
		parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
	except ValueError as error:
		raise ReplayInputError(f"invalid timestamp {value!r}") from error
	return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed


def _iso(value: datetime) -> str:
	return value.isoformat() + "Z"


def _number(value, label, *, positive=False):
	try:
		finite = not isinstance(value, bool) and isinstance(value, int | float) and math.isfinite(value)
	except OverflowError:
		finite = False
	if not finite:
		raise ReplayInputError(f"{label} must be a finite number")
	if value < 0 or (positive and value == 0):
		raise ReplayInputError(f"{label} must be {'positive' if positive else 'nonnegative'}")


def _keys(value, required, optional=(), *, label):
	if not isinstance(value, dict):
		raise ReplayInputError(f"{label} must be an object")
	missing, extra = set(required) - value.keys(), value.keys() - set(required) - set(optional)
	if missing or extra:
		raise ReplayInputError(f"{label}: missing {sorted(missing)}, unexpected {sorted(extra)}")


def validate_scenario(spec):
	_keys(
		spec,
		{"id", "description", "machine", "window", "stale_after_minutes", "arrivals", "expected"},
		{"ideal_cycle_seconds"},
		label="scenario",
	)
	if not isinstance(spec["id"], str) or not spec["id"].strip():
		raise ReplayInputError("scenario id must be a nonempty string")
	if not isinstance(spec["description"], str) or not spec["description"].strip():
		raise ReplayInputError("scenario description must explain its acceptance criteria")
	_keys(spec["machine"], {"source_id"}, {"counter_rollover"}, label="machine")
	if not isinstance(spec["machine"]["source_id"], str) or not spec["machine"]["source_id"]:
		raise ReplayInputError("machine.source_id must be a nonempty string")
	rollover = spec["machine"].get("counter_rollover")
	if rollover is not None:
		_number(rollover, "counter_rollover", positive=True)
	_keys(spec["window"], {"start", "end"}, label="window")
	if _time(spec["window"]["end"]) <= _time(spec["window"]["start"]):
		raise ReplayInputError("window end must be after start")
	_number(spec["stale_after_minutes"], "stale_after_minutes", positive=True)
	if spec.get("ideal_cycle_seconds") is not None:
		_number(spec["ideal_cycle_seconds"], "ideal_cycle_seconds", positive=True)
	if not isinstance(spec["arrivals"], list):
		raise ReplayInputError("arrivals must be an array in reception order")
	previous = None
	for arrival in spec["arrivals"]:
		_keys(arrival, {"received_at", "event"}, {"signature"}, label="arrival")
		received = _time(arrival["received_at"])
		if previous is not None and received < previous:
			raise ReplayInputError("received_at must be nondecreasing; do not sort away arrival order")
		previous = received
		event = arrival["event"]
		if not isinstance(event, dict) or not isinstance(event.get("id"), str) or not event["id"]:
			raise ReplayInputError("each event needs an explicit nonempty string id")
		_time(event.get("timestamp"))
		if event.get("machine", event.get("source_id")) != spec["machine"]["source_id"]:
			raise ReplayInputError("an event must name the scenario's machine")
		if not isinstance(arrival.get("signature", "valid"), str) or arrival.get(
			"signature", "valid"
		) not in {"valid", "invalid", "expired"}:
			raise ReplayInputError("signature must be valid, invalid or expired")
	expected = spec["expected"]
	_keys(expected, {"totals", "outcomes", "deltas", "ledger", "watchdog_events"}, {"oee"}, label="expected")
	if not isinstance(expected["totals"], dict):
		raise ReplayInputError("expected.totals must be a counter-name-to-number object")
	for name, value in expected["totals"].items():
		if not isinstance(name, str) or not name:
			raise ReplayInputError("expected counter names must be nonempty strings")
		_number(value, f"expected.totals.{name}")
	_keys(expected["ledger"], LEDGER_FIELDS, label="expected.ledger")
	for key, value in expected["ledger"].items():
		_number(value, f"expected.ledger.{key}")
	for key in ("outcomes", "deltas"):
		if not isinstance(expected[key], list) or len(expected[key]) != len(spec["arrivals"]):
			raise ReplayInputError(f"expected.{key} must have one item per arrival")
	if any(not isinstance(x, str) or x not in OUTCOMES for x in expected["outcomes"]):
		raise ReplayInputError("expected.outcomes has an unsupported outcome")
	for value in expected["deltas"]:
		if value is not None:
			_number(value, "expected delta")
	if not isinstance(expected["watchdog_events"], list):
		raise ReplayInputError("expected.watchdog_events must be an array")
	for value in expected["watchdog_events"]:
		_time(value)
	if "oee" in expected:
		_keys(expected["oee"], OEE_FIELDS, label="expected.oee")
		for key, value in expected["oee"].items():
			_number(value, f"expected.oee.{key}")


def load_scenarios(path=SCENARIOS) -> list[dict]:
	try:
		data = json.loads(Path(path).read_text(encoding="utf-8"), parse_constant=_bad_constant)
	except (OSError, ValueError) as error:
		raise ReplayInputError(f"cannot read scenarios: {error}") from error
	_keys(data, {"schema_version", "scenarios"}, label="scenario file")
	if data["schema_version"] != 1 or isinstance(data["schema_version"], bool):
		raise ReplayInputError("unsupported replay schema_version; expected 1")
	if not isinstance(data["scenarios"], list) or not data["scenarios"]:
		raise ReplayInputError("scenario file must contain at least one scenario")
	seen = set()
	for spec in data["scenarios"]:
		validate_scenario(spec)
		if spec["id"] in seen:
			raise ReplayInputError(f"duplicate scenario id {spec['id']!r}")
		seen.add(spec["id"])
	return data["scenarios"]


def _bad_constant(value: str) -> NoReturn:
	raise ReplayInputError(f"nonfinite JSON value {value!r}")


def _module_file(module: ModuleType) -> Path:
	filename = getattr(module, "__file__", None)
	if filename is None:
		raise ReplayInputError(f"{module.__name__} has no source file to verify")
	return Path(filename).resolve()


def load_components(root: Path) -> dict[str, ModuleType]:
	"""Import only pure modules, and fail if this process already imported a different checkout."""
	sys.path.insert(0, str(root))
	components = {}
	for name, dotted in {
		"counters": "foames.foames_mes.counters",
		"oee": "foames.foames_mes.oee",
		"mapping": "foames.foames_mes.gateway.mapping",
		"signing": "foames.foames_mes.signing",
	}.items():
		mod = importlib.import_module(dotted)
		actual = _module_file(mod)
		wanted = root / (dotted.replace(".", "/") + ".py")
		if actual != wanted:
			raise ReplayInputError(f"{dotted} came from another checkout; start a fresh Python process")
		components[name] = mod
	return components


def simulate(spec: dict, components: dict) -> dict:
	"""Execute real pure functions within the explicit reception-time/watchdog projection.

	A watchdog is checked before each arrival and at the end. Its event is stamped at the lost
	signal deadline, not at the later time the replay advances. Any fresh accepted event extends
	last-seen; only a State/Alarm event changes state. Historical backfill cannot extend last-seen
	or replace the current state; its source timestamp still contributes to the historical ledger.
	"""
	validate_scenario(spec)
	mapping, counters, oee, signing = (components[k] for k in ("mapping", "counters", "oee", "signing"))
	start, end = (_time(spec["window"][k]) for k in ("start", "end"))
	threshold = timedelta(minutes=spec["stale_after_minutes"])
	seen: set[str] = set()
	latest: dict[str, tuple[datetime, float]] = {}
	totals: dict[str, float] = {}
	trace: list[dict] = []
	changes: list[tuple[datetime, str]] = []
	watchdog: list[str] = []
	last_seen: datetime | None = None
	last_state_at: datetime | None = None
	live_state = "Unknown"

	def advance(clock):
		nonlocal live_state
		if last_seen is not None and live_state not in {"Unknown", "Down"} and last_seen + threshold < clock:
			at = last_seen + threshold
			changes.append((at, "Unknown"))
			watchdog.append(_iso(at))
			live_state = "Unknown"

	for arrival in spec["arrivals"]:
		received = _time(arrival["received_at"])
		advance(received)
		raw = arrival["event"]
		row: dict = {
			"id": raw["id"],
			"received_at": _iso(received),
			"source_timestamp": raw["timestamp"],
			"delta": None,
		}
		body = json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()
		now = int(received.replace(tzinfo=timezone.utc).timestamp())
		stamp = now - 301 if arrival.get("signature") == "expired" else now
		digest = hmac.new(TEST_KEY.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
		if arrival.get("signature") == "invalid":
			digest = "0" * 64
		if not signing.verify(TEST_KEY, stamp, body, digest, now=now):
			row["outcome"] = "signature-rejected"
			trace.append(row)
			continue
		try:
			event = mapping.normalise_event(raw, source="Webhook", tz=timezone.utc)
		except mapping.EventError as error:
			row.update(outcome="event-rejected", reason=str(error))
			trace.append(row)
			continue
		if event["event_key"] in seen:
			row["outcome"] = "duplicate"
			trace.append(row)
			continue
		seen.add(event["event_key"])
		at, kind = event["timestamp"], event["event_type"]
		row.update(outcome="accepted", event_type=kind, source_timestamp=_iso(at))
		if kind == "Count":
			name, value = event["counter_name"], event["counter_value"]
			before = latest.get(name)
			delta = (
				0.0
				if before and at < before[0]
				else counters.counter_delta(
					before[1] if before else None, value, spec["machine"].get("counter_rollover")
				)
			)
			row.update(counter=name, delta=delta)
			if before is None or at >= before[0]:
				latest[name] = (at, value)
			if start <= at < end:
				totals[name] = totals.get(name, 0.0) + delta
		elif kind in {"State", "Alarm"}:
			state = "Down" if kind == "Alarm" else event["state"]
			changes.append((at, state))
			if (last_state_at is None or at >= last_state_at) and (last_seen is None or at >= last_seen):
				last_state_at, live_state = at, state
			row["state"] = state
		last_seen = max(last_seen, at) if last_seen is not None else at
		trace.append(row)
	advance(max(end, _time(spec["arrivals"][-1]["received_at"])) if spec["arrivals"] else end)
	state, cursor, intervals = "Unknown", start, []
	for at, new_state in sorted(changes, key=lambda x: x[0]):
		if at <= start:
			state = new_state
		elif at < end:
			intervals.append(((at - cursor).total_seconds() / 60, state, False))
			cursor, state = at, new_state
	intervals.append(((end - cursor).total_seconds() / 60, state, False))
	ledger = oee.ledger_from_states(intervals, (end - start).total_seconds() / 60)
	good, scrap = counters.good_and_scrap(totals)
	result = oee.compute_oee(ledger, good, scrap, spec.get("ideal_cycle_seconds"))
	return {
		"totals": totals,
		"outcomes": [r["outcome"] for r in trace],
		"deltas": [r["delta"] for r in trace],
		"watchdog_events": watchdog,
		"ledger": asdict(ledger),
		"oee": {name: getattr(result, name) for name in sorted(OEE_FIELDS)},
		"trace": trace,
		"intervals": intervals,
		"notes": result.notes,
	}


def _equal(expected, observed):
	if isinstance(expected, bool):
		return type(observed) is bool and expected == observed
	if isinstance(expected, int | float):
		return (
			not isinstance(observed, bool)
			and isinstance(observed, int | float)
			and math.isclose(expected, observed, rel_tol=1e-9, abs_tol=1e-9)
		)
	if isinstance(expected, list):
		return (
			isinstance(observed, list)
			and len(expected) == len(observed)
			and all(_equal(a, b) for a, b in zip(expected, observed, strict=True))
		)
	return expected == observed


def verify_scenario(spec: dict, components: dict) -> dict:
	checks: list[Check] = []
	observed: dict | None = None
	error: str | None = None
	try:
		observed = simulate(spec, components)
		json.dumps(observed, allow_nan=False)
		for group, expected in spec["expected"].items():
			if group == "watchdog_events":
				expected = [_iso(_time(value)) for value in expected]
			actual = observed[group]
			if isinstance(expected, dict):
				checks.append(
					Check(f"{group}/keys", set(actual) == set(expected), sorted(expected), sorted(actual))
				)
				for key, value in expected.items():
					checks.append(
						Check(f"{group}/{key}", _equal(value, actual.get(key)), value, actual.get(key))
					)
			else:
				checks.append(Check(group, _equal(expected, actual), expected, actual))
		ledger = observed["ledger"]
		accounted = sum(v for k, v in ledger.items() if k != "planned_minutes")
		checks.append(
			Check(
				"ledger/accounted-once",
				_equal(ledger["planned_minutes"], accounted),
				ledger["planned_minutes"],
				accounted,
			)
		)
	except Exception as exc:
		error = f"{type(exc).__name__}: {exc}"
		observed = None
	return {
		"scenario": spec["id"],
		"description": spec["description"],
		"passed": error is None and bool(checks) and all(c.passed for c in checks),
		"error": error,
		"checks": [c.as_dict() for c in checks],
		"observed": observed,
		"scenario_sha256": hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest(),
	}


def evidence(specs: list[dict], root: Path) -> dict:
	components = load_components(root)
	files = {
		_module_file(module).relative_to(root).as_posix(): hashlib.sha256(
			_module_file(module).read_bytes()
		).hexdigest()
		for module in components.values()
	}
	commit = None
	try:
		git = shutil.which("git")
		if git:
			commit = subprocess.run(
				[str(Path(git).resolve()), "rev-parse", "HEAD"],
				cwd=root,
				capture_output=True,
				text=True,
				check=True,
			).stdout.strip()
	except (OSError, subprocess.SubprocessError):
		commit = None
	results = [verify_scenario(spec, components) for spec in specs]
	return {
		"schema_version": 1,
		"kind": "offline-fault-replay",
		"passed": bool(results) and all(r["passed"] for r in results),
		"source": {
			"checkout": str(root),
			"commit": commit,
			"component_sha256": files,
			"runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
		},
		"limits": LIMITS,
		"results": results,
	}


def render(report: dict) -> str:
	lines = [
		"# Offline machine-data fault replay",
		"",
		"| Scenario | Result | Checks |",
		"| --- | --- | ---: |",
	]
	for result in report["results"]:
		passed = sum(c["passed"] for c in result["checks"])
		lines.append(
			f"| `{result['scenario']}` | {'pass' if result['passed'] else 'FAIL'} | {passed}/{len(result['checks'])} |"
		)
	for result in report["results"]:
		if result["passed"]:
			continue
		lines.extend(["", f"## {result['scenario']}", ""])
		if result["error"]:
			lines.append(result["error"])
		for check in result["checks"]:
			if not check["passed"]:
				lines.append(
					f"- `{check['id']}`: expected `{check['expected']}`, observed `{check['observed']}`"
				)
	lines.extend(["", "## Evidence limits", "", *[f"- {limit}" for limit in report["limits"]], ""])
	return "\n".join(lines)


def cmd_replay(opts) -> int:
	try:
		specs = load_scenarios(opts.scenario_file)
		if opts.replay_command == "list":
			for spec in specs:
				print(f"{spec['id']}: {spec['description']}")
			return 0
		if opts.scenarios:
			missing = set(opts.scenarios) - {s["id"] for s in specs}
			if missing:
				raise ReplayInputError(f"unknown scenario(s): {', '.join(sorted(missing))}")
			specs = [s for s in specs if s["id"] in opts.scenarios]
		try:
			root = repo_root(opts.repo)
		except SystemExit as error:
			raise ReplayInputError(str(error)) from error
		report = evidence(specs, root)
		text = render(report)
		if opts.out:
			folder = Path(opts.out)
			folder.mkdir(parents=True, exist_ok=True)
			(folder / "fault-replay.json").write_text(
				json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
			)
			(folder / "fault-replay.md").write_text(text, encoding="utf-8")
		print(text)
		return 0 if report["passed"] else 1
	except (ReplayInputError, OSError) as error:
		print(f"fault replay: {error}", file=sys.stderr)
		return 2


def add_parser(sub):
	parser = sub.add_parser("replay", help="offline machine-data fault scenarios; never connects to a site")
	actions = parser.add_subparsers(dest="replay_command", required=True)
	for name in ("list", "verify"):
		command = actions.add_parser(
			name,
			help="list scenarios"
			if name == "list"
			else "verify pure functions against golden fault scenarios",
		)
		command.add_argument("--scenario-file", type=Path, default=SCENARIOS)
		command.set_defaults(fn=cmd_replay)
		if name == "verify":
			command.add_argument("--scenarios", nargs="+", help="scenario ids (default: all)")
			command.add_argument("--repo", help="FoaMES checkout to test")
			command.add_argument("--out", help="write fault-replay.json and fault-replay.md here")
