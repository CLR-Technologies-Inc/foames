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

"""PQ load, stress and soak profiles and their analysis. No Frappe dependency.

A PQ of the MES itself asks whether the system keeps up under the load it will carry, at peak and
over time. The runner (`pq_stress.py`) drives a test site with signed machine-event ingest and
concurrent read users, and samples queue backlogs; this module holds the parts that need no
network:

- **Profiles**: smoke, load, stress and soak, as an ingest rate in events per second over time (a
  ramp, a hold and, for stress, steps above the expected peak), a number of read users and a
  duration.
- **Analysis**: the samples grouped into fixed windows, with per-window throughput, error rate and
  latency percentiles, and the run's overall figures.
- **Evidence**: the windows as an Implicit Validation dataset, and a definition whose statistical
  checks state the acceptance limits, so the run is stored as hashed evidence a PQ can cite by ID.
  A soak run adds a Statistical Control check on latency: a soak passes only when latency stays
  stable over the whole window, not just below a limit.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

# steps: the ingest rate in each part of the run after the ramp, as multiples of the base rate
PROFILES = {
	"smoke": {"duration": 150, "ramp": 30, "users": 2, "steps": (1.0,)},
	"load": {"duration": 900, "ramp": 120, "users": 10, "steps": (1.0,)},
	"stress": {"duration": 1200, "ramp": 120, "users": 20, "steps": (1.0, 1.5, 2.0, 3.0)},
	"soak": {"duration": 8 * 3600, "ramp": 300, "users": 10, "steps": (1.0,)},
}

DEFAULT_LIMITS = {
	"ingest_p95_ms": 1000.0,
	"read_p95_ms": 2000.0,
	"error_rate_pct": 1.0,
	"backlog_max": 500.0,
	"visibility_lag_ms": 5000.0,
	"min_throughput_ratio": 0.95,
}

MIN_WINDOWS = 25


def profile(name: str, base_rate: float, **overrides) -> dict:
	"""A named profile with its numbers filled in; duration, ramp, users and steps can be
	overridden."""
	if name not in PROFILES:
		raise ValueError(f"unknown profile {name!r}; use one of {', '.join(PROFILES)}")
	if base_rate is None or float(base_rate) <= 0:
		raise ValueError("the base ingest rate must be above 0 events per second")
	out: dict = {"name": name, "base_rate": float(base_rate), **PROFILES[name]}
	out.update({k: v for k, v in overrides.items() if v is not None})
	out["duration"], out["ramp"], out["users"] = (
		float(out["duration"]),
		float(out["ramp"]),
		int(out["users"]),
	)  # skipcq: TYP-050
	if out["duration"] <= 0 or out["ramp"] < 0 or out["ramp"] >= out["duration"]:  # skipcq: TYP-052
		raise ValueError("the ramp must be shorter than the duration, and both positive")
	if out["users"] < 0:  # skipcq: TYP-052
		raise ValueError("users cannot be negative")
	out["steps"] = tuple(float(s) for s in out["steps"])
	if not out["steps"] or any(s <= 0 for s in out["steps"]):
		raise ValueError("each step must be a positive multiple of the base rate")
	out["window"] = window_seconds(out["duration"])  # skipcq: TYP-050
	return out


def window_seconds(duration: float) -> int:
	"""The analysis window: short enough to give at least MIN_WINDOWS windows, from 1 s to 60 s."""
	return int(max(1, min(60, duration // MIN_WINDOWS)))


def rate_at(prof: dict, elapsed: float) -> float:
	"""Target ingest rate (events/s) at `elapsed` seconds: a linear ramp to the first step, then the
	steps in equal parts of the rest of the run."""
	if elapsed < 0 or elapsed >= prof["duration"]:
		return 0.0
	base, steps, ramp = prof["base_rate"], prof["steps"], prof["ramp"]
	if elapsed < ramp:
		return base * steps[0] * elapsed / ramp
	part = (prof["duration"] - ramp) / len(steps)
	index = min(int((elapsed - ramp) // part), len(steps) - 1)
	return base * steps[index]


def expected_steady_rate(prof: dict) -> float:
	"""The offered rate after the ramp, for a single-step profile (load, soak)."""
	return prof["base_rate"] * prof["steps"][0]


def schedule(prof: dict, tick: float = 0.1) -> list[float]:
	"""Send times (seconds from the start) for an open-loop ingest at the profile's rate, so a slow
	server does not slow the offered load down."""
	times, credit = [], 0.0
	ticks = round(prof["duration"] / tick)
	for i in range(ticks):
		t = i * tick
		credit += rate_at(prof, t) * tick
		while credit >= 1.0 - 1e-9:
			times.append(round(t, 3))
			credit -= 1.0
	return times


def percentile(values: list[float], p: float) -> float | None:
	"""Linear-interpolated percentile (0 to 100), None for no values."""
	if not values:
		return None
	data = sorted(float(v) for v in values)
	rank = (len(data) - 1) * p / 100.0
	low = math.floor(rank)
	high = min(low + 1, len(data) - 1)
	return data[low] + (data[high] - data[low]) * (rank - low)


def windows(samples: list[dict], duration: float, width: int) -> list[dict]:
	"""Group samples into windows of `width` seconds.

	Each sample: {"t": seconds from start, "kind": "ingest" | "read" | "backlog" | "visibility",
	"ms": latency, "ok": bool, "n": events carried (ingest), "value": a sampled number (backlog)}.
	Returns per window: start, ingest_events, ingest_rate, ingest_p95_ms, read_p95_ms, requests,
	errors, error_rate_pct, backlog_max, visibility_lag_ms (None where nothing was sampled)."""
	count = max(1, math.ceil(duration / width))
	acc: list[dict[str, list[float]]] = [
		{"ingest": [], "read": [], "backlog": [], "visibility": []} for _ in range(count)
	]  # skipcq: TYP-068
	out: list[dict] = [
		{"start": i * width, "ingest_events": 0, "requests": 0, "errors": 0} for i in range(count)
	]
	for s in samples:
		i = int(float(s["t"]) // width)
		if i < 0 or i >= count:
			continue
		w, a, kind = out[i], acc[i], s.get("kind")
		if kind in ("ingest", "read"):
			w["requests"] += 1
			if not s.get("ok"):
				w["errors"] += 1
			elif kind == "ingest":
				w["ingest_events"] += int(s.get("n") or 1)
			if s.get("ms") is not None:
				a[kind].append(float(s["ms"]))
		elif kind == "backlog" and s.get("value") is not None:
			a["backlog"].append(float(s["value"]))
		elif kind == "visibility" and s.get("ms") is not None:
			a["visibility"].append(float(s["ms"]))
	for w, a in zip(out, acc, strict=True):
		w["ingest_rate"] = w["ingest_events"] / width  # skipcq: TYP-060
		w["ingest_p95_ms"] = percentile(a["ingest"], 95)  # skipcq: TYP-060
		w["read_p95_ms"] = percentile(a["read"], 95)  # skipcq: TYP-060
		w["error_rate_pct"] = (
			100.0 * w["errors"] / w["requests"] if w["requests"] else None
		)  # skipcq: TYP-060
		w["backlog_max"] = max(a["backlog"]) if a["backlog"] else None  # skipcq: TYP-060
		w["visibility_lag_ms"] = max(a["visibility"]) if a["visibility"] else None  # skipcq: TYP-060
	return out


def summary(samples: list[dict], prof: dict) -> dict:
	"""The run's overall figures: offered and accepted ingest, latency percentiles, errors."""
	ingest = [s for s in samples if s.get("kind") == "ingest"]
	reads = [s for s in samples if s.get("kind") == "read"]
	offered = sum(int(s.get("n") or 1) for s in ingest)
	accepted = sum(int(s.get("n") or 1) for s in ingest if s.get("ok"))
	requests = len(ingest) + len(reads)
	errors = sum(1 for s in ingest + reads if not s.get("ok"))
	out = {
		"profile": prof["name"],
		"duration_s": prof["duration"],
		"offered_events": offered,
		"accepted_events": accepted,
		"throughput_ratio": accepted / offered if offered else None,
		"requests": requests,
		"errors": errors,
		"error_rate_pct": 100.0 * errors / requests if requests else None,
	}
	for kind, group in (("ingest", ingest), ("read", reads)):
		ms = [float(s["ms"]) for s in group if s.get("ms") is not None]
		for p in (50, 95, 99):
			out[f"{kind}_p{p}_ms"] = percentile(ms, p)
		out[f"{kind}_max_ms"] = max(ms) if ms else None
	backlog = [
		float(s["value"]) for s in samples if s.get("kind") == "backlog" and s.get("value") is not None
	]
	out["backlog_max"] = max(backlog) if backlog else None
	vis = [float(s["ms"]) for s in samples if s.get("kind") == "visibility" and s.get("ms") is not None]
	out["visibility_lag_max_ms"] = max(vis) if vis else None
	return out


# measurement name in the dataset, window field, unit
SERIES = (
	("ingest_p95_ms", "ingest_p95_ms", "ms"),
	("read_p95_ms", "read_p95_ms", "ms"),
	("error_rate_pct", "error_rate_pct", "%"),
	("ingest_rate", "ingest_rate", "events/s"),
	("backlog_max", "backlog_max", "count"),
	("visibility_lag_ms", "visibility_lag_ms", "ms"),
)


def _utc(started: datetime) -> datetime:
	return (
		started.replace(tzinfo=timezone.utc) if started.tzinfo is None else started.astimezone(timezone.utc)
	)


def dataset(run_id: str, started: datetime, prof: dict, wins: list[dict]) -> dict:
	"""The windows as an Implicit Validation dataset: one series per figure, one point per window
	that has a value, stamped at the window's end in UTC. `ingest_rate_steady` holds the achieved
	rate in the whole windows after the ramp (the last window may be partial and is left out)."""
	started, width = _utc(started), prof["window"]

	def stamp(w):
		return (started + timedelta(seconds=w["start"] + width)).isoformat()

	measurements = {}
	for name, field, unit in SERIES:
		points = [{"t": stamp(w), "v": round(float(w[field]), 6)} for w in wins if w.get(field) is not None]
		if points:
			measurements[name] = {"unit": unit, "points": points}
	steady = [
		{"t": stamp(w), "v": round(w["ingest_rate"], 6)}
		for w in wins[:-1]
		if w["start"] >= prof["ramp"] and w["start"] + width <= prof["duration"]
	]
	if steady:
		measurements["ingest_rate_steady"] = {"unit": "events/s", "points": steady}
	return {"id": run_id, "measurements": measurements}


def _range(key, measurement, unit, criticality, upper=None, lower=None, blocking=True) -> dict:
	check = {
		"key": key,
		"kind": "statistical",
		"measurement": measurement,
		"unit": unit,
		"check_type": "Numeric Range",
		"criticality": criticality,
		"blocking": blocking,
		"source": "PQ performance requirement",
	}
	if upper is not None:
		check["upper_limit"] = upper
	if lower is not None:
		check["lower_limit"] = lower
	return check


def definition(prof: dict, limits: dict | None = None, *, ingest: bool = True) -> dict:
	"""An Implicit Validation definition stating the PQ acceptance limits for this profile.

	Every check is statistical, over the per-window series: ingest and read p95 latency and the error
	rate under their limits (blocking); queue backlog and ingest-to-visible lag under theirs
	(warnings). Load and soak add achieved ingest of at least `min_throughput_ratio` of the offered
	steady rate. Soak adds a Statistical Control check on ingest latency, so drift over the window
	fails the run. A stress run steps past the expected peak on purpose: read its windows to find
	where the limits are first crossed. A read-only run (`ingest=False`) states only the read,
	error-rate and backlog checks, since it measures nothing about ingest."""
	lim = {**DEFAULT_LIMITS, **{k: v for k, v in (limits or {}).items() if v is not None}}
	unknown = set(limits or {}) - set(DEFAULT_LIMITS)
	if unknown:
		raise ValueError(f"unknown limits: {', '.join(sorted(unknown))}")
	checks = [
		_range("read-latency", "read_p95_ms", "ms", "High", upper=lim["read_p95_ms"]),
		_range("error-rate", "error_rate_pct", "%", "Critical", upper=lim["error_rate_pct"]),
		_range("queue-backlog", "backlog_max", "count", "Medium", upper=lim["backlog_max"], blocking=False),
	]
	if not ingest:
		return _definition(prof, checks)
	checks.insert(0, _range("ingest-latency", "ingest_p95_ms", "ms", "High", upper=lim["ingest_p95_ms"]))
	checks.append(
		_range(
			"visibility-lag",
			"visibility_lag_ms",
			"ms",
			"Medium",
			upper=lim["visibility_lag_ms"],
			blocking=False,
		)
	)
	if prof["name"] in ("load", "soak"):
		floor = round(expected_steady_rate(prof) * lim["min_throughput_ratio"], 6)
		checks.append(_range("ingest-throughput", "ingest_rate_steady", "events/s", "High", lower=floor))
	if prof["name"] == "soak":
		checks.append(
			{
				"key": "ingest-latency-stable",
				"kind": "statistical",
				"measurement": "ingest_p95_ms",
				"unit": "ms",
				"check_type": "Statistical Control",
				"rule_set": "Western Electric",
				"min_points": MIN_WINDOWS,
				"criticality": "High",
				"blocking": True,
				"source": "PQ soak: latency stays in control over the window",
			}
		)
	return _definition(prof, checks)


def _definition(prof: dict, checks: list) -> dict:
	return {
		"schema": "foames.implicit-validation/1.0",
		"name": f"MES PQ {prof['name']} run",
		"version": "1",
		"checks": checks,
	}


def first_breach(wins: list[dict], limits: dict | None = None) -> dict | None:
	"""For a stress run: the first window where ingest p95, read p95 or the error rate crosses its
	limit, with the offered rate there. None when no window does."""
	lim = {**DEFAULT_LIMITS, **(limits or {})}
	for w in wins:
		for field in ("ingest_p95_ms", "read_p95_ms", "error_rate_pct"):
			if w.get(field) is not None and w[field] > lim[field]:
				return {"window_start_s": w["start"], "figure": field, "value": w[field], "limit": lim[field]}
	return None
