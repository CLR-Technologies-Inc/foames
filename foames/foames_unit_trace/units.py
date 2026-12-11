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


"""Unit trace: which produced unit an AI call or a measurement concerns. No Frappe dependency.

A unit is anything FoaMES makes and identifies: a serial-numbered part, a batch, a lot, a container
or a work order. Its designation may change along the process (a batch split into serials), so a
unit is named by a type and an id, written as one key: ``serial:SN-0042``, ``batch:B-17``.

An AI call is tied to a unit in this order of precedence:

1. Explicit: the caller put the unit in the request metadata or tags.
2. Session: the call's session (a chat conversation, a workflow run) was linked to a unit.
3. Machine visit: the call names a machine, and exactly one unit was on that machine at the time.

A measurement names its unit explicitly in the machine event, or belongs to every unit that was on
the machine when it was taken. The unit trace therefore never guesses between two units.
"""

from __future__ import annotations

import math
import statistics
from datetime import datetime, timezone

UNIT_TYPES = ("Serial", "Batch", "Lot", "Container", "Work Order")
RESOLUTIONS = ("Explicit", "Session", "Machine Visit", "Ambiguous", "Unresolved")
TAG_PREFIX = "foames-unit:"
MAX_ID = 140

# Metadata keys a caller may set on a gateway request or a machine event. "foames_unit" holds a unit
# key or an object {"type": ..., "id": ...}; the split pair is accepted too, so a header template can
# fill each half. A bare "unit" is not read: on a measurement it is the engineering unit ("degC").
UNIT_KEYS = ("foames_unit",)
TYPE_KEYS = ("foames_unit_type",)
ID_KEYS = ("foames_unit_id",)
MACHINE_KEYS = ("foames_machine", "machine")
RUN_KEYS = ("foames_workflow_run_id", "workflow_run_id", "hatchet_run_id")
PURPOSE_KEYS = ("foames_purpose", "purpose", "generation_name")


class UnitError(ValueError):
	"""A unit reference that cannot be used, with a plain reason."""


def _type_slug(unit_type: str) -> str:
	return unit_type.strip().lower().replace(" ", "-")


_SLUGS = {_type_slug(t): t for t in UNIT_TYPES}


def normalise_type(unit_type) -> str:
	"""The canonical unit type for a label or key slug ("serial", "Work Order", "work-order")."""
	text = str(unit_type or "").strip()
	if text in UNIT_TYPES:
		return text
	found = _SLUGS.get(_type_slug(text))
	if not found:
		raise UnitError(f"unit type must be one of {', '.join(UNIT_TYPES)}, not {text!r}")
	return found


def normalise_id(unit_id) -> str:
	text = str(unit_id if unit_id is not None else "").strip()
	if not text:
		raise UnitError("a unit needs an id")
	if len(text) > MAX_ID:
		raise UnitError(f"a unit id may have at most {MAX_ID} characters")
	if any(ord(c) < 32 for c in text):
		raise UnitError("a unit id may not contain control characters")
	return text


def unit_key(unit_type, unit_id) -> str:
	"""The one-string key of a unit, ``<type slug>:<id>``. The id keeps its case."""
	return f"{_type_slug(normalise_type(unit_type))}:{normalise_id(unit_id)}"


def parse_unit_key(key) -> tuple[str, str]:
	"""(type, id) from a unit key. The id may itself contain colons."""
	text = str(key or "").strip()
	if text.startswith(TAG_PREFIX):
		text = text[len(TAG_PREFIX) :]
	slug, sep, ident = text.partition(":")
	if not sep:
		raise UnitError(f"a unit key looks like 'serial:SN-1', not {text!r}")
	return normalise_type(slug), normalise_id(ident)


def _first(mapping: dict, keys) -> object:
	for key in keys:
		value = mapping.get(key)
		if value not in (None, ""):
			return value
	return None


def unit_from_mapping(mapping) -> tuple[str, str] | None:
	"""The unit a request or event names, or None when it names none.

	Accepts ``{"foames_unit": "serial:SN-1"}``, ``{"foames_unit": {"type": ..., "id": ...}}``,
	``{"foames_unit_type": ..., "foames_unit_id": ...}``, and a
	``foames-unit:serial:SN-1`` entry in ``tags``. Raises UnitError for a malformed reference, so a
	caller's mistake is reported rather than silently dropped."""
	if not isinstance(mapping, dict):
		return None
	value = _first(mapping, UNIT_KEYS)
	if isinstance(value, dict):
		return normalise_type(value.get("type") or value.get("unit_type")), normalise_id(
			value.get("id") or value.get("unit_id")
		)
	if isinstance(value, str):
		return parse_unit_key(value)
	if value is not None:
		raise UnitError(f"foames_unit must be text or an object, not {type(value).__name__}")
	unit_type, unit_id = _first(mapping, TYPE_KEYS), _first(mapping, ID_KEYS)
	if unit_type or unit_id:
		return normalise_type(unit_type), normalise_id(unit_id)
	for tag in mapping.get("tags") or []:
		if isinstance(tag, str) and tag.startswith(TAG_PREFIX):
			return parse_unit_key(tag)
	return None


def unit_tag(unit_type, unit_id) -> str:
	"""The request tag that names a unit, for gateways that pass tags but not metadata."""
	return TAG_PREFIX + unit_key(unit_type, unit_id)


# Time --------------------------------------------------------------------------------------------


def to_datetime(value, tz=None) -> datetime | None:
	"""A naive datetime from epoch seconds, an ISO string or a datetime.

	Epoch seconds and zone-aware values are converted to `tz` (UTC when None), the zone the site
	stores naive datetimes in. A naive value is taken to be in that zone already."""
	if value in (None, ""):
		return None
	if isinstance(value, datetime):
		dt = value
	elif isinstance(value, (int, float)):
		if not math.isfinite(value):
			return None
		try:
			dt = datetime.fromtimestamp(float(value), tz=timezone.utc)
		except (OverflowError, OSError, ValueError):
			return None  # outside the range a datetime can hold
	else:
		text = str(value).strip()
		try:
			return to_datetime(float(text), tz)
		except ValueError:
			pass
		try:
			dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
		except ValueError:
			return None
	if dt.tzinfo is not None:
		dt = dt.astimezone(tz or timezone.utc).replace(tzinfo=None)
	return dt


# Visits ------------------------------------------------------------------------------------------


def units_on_machine(visits, machine: str, at) -> list[tuple[str, str]]:
	"""The units on `machine` at `at`: visits that started at or before it and had not ended.

	Each visit is a mapping with machine, unit_type, unit_id, started_on and ended_on (None while
	open). A visit's end is exclusive, so a unit that leaves as the next arrives is not counted twice."""
	at = to_datetime(at)
	if at is None or not machine:
		return []
	found = []
	for visit in visits or []:
		if visit.get("machine") != machine:
			continue
		start, end = to_datetime(visit.get("started_on")), to_datetime(visit.get("ended_on"))
		if start is None or start > at or (end is not None and end <= at):
			continue
		unit = (normalise_type(visit.get("unit_type")), normalise_id(visit.get("unit_id")))
		if unit not in found:
			found.append(unit)
	return found


def resolve_unit(explicit=None, session_unit=None, machine_units=None) -> tuple[str | None, str | None, str]:
	"""(unit type, unit id, resolution) by the precedence in the module docstring."""
	if explicit:
		return explicit[0], explicit[1], "Explicit"
	if session_unit:
		return session_unit[0], session_unit[1], "Session"
	units = list(machine_units or [])
	if len(units) == 1:
		return units[0][0], units[0][1], "Machine Visit"
	if len(units) > 1:
		return None, None, "Ambiguous"
	return None, None, "Unresolved"


# Gateway payloads --------------------------------------------------------------------------------


def _number(value, cast=float):
	try:
		number = cast(value)
	except (TypeError, ValueError):
		return None
	if isinstance(number, float) and not math.isfinite(number):
		return None
	return number


def _text(value, limit=140):
	if value in (None, ""):
		return None
	return str(value)[:limit]


def ai_call_from_gateway(payload: dict, store_text: bool = False, tz=None) -> dict:
	"""AI Call Record fields from one gateway log entry.

	The entry is LiteLLM's StandardLoggingPayload (what its logging callbacks receive); the same
	keys from another gateway work too. Prompt and response text is kept only when `store_text`;
	otherwise only counts, cost, timing and identifiers are recorded. Times are given in `tz` (see
	`to_datetime`). Raises UnitError when the
	request named a unit that cannot be used, and ValueError when the entry has no id."""
	if not isinstance(payload, dict):
		raise ValueError("a log entry must be an object")
	call_id = _text(payload.get("id") or payload.get("litellm_call_id"))
	if not call_id:
		raise ValueError("a log entry needs an id")
	metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
	requester = (
		metadata.get("requester_metadata") if isinstance(metadata.get("requester_metadata"), dict) else {}
	)
	spend = (
		metadata.get("spend_logs_metadata") if isinstance(metadata.get("spend_logs_metadata"), dict) else {}
	)
	tags = [t for t in (payload.get("request_tags") or metadata.get("tags") or []) if isinstance(t, str)]
	# The caller's own metadata wins over the proxy's, then spend-log metadata, then tags.
	context = {**spend, **requester, "tags": tags}
	explicit = unit_from_mapping(context)

	started, ended = to_datetime(payload.get("startTime"), tz), to_datetime(payload.get("endTime"), tz)
	# Elapsed time from UTC values, so a daylight-saving change in `tz` cannot skew it.
	started_utc, ended_utc = to_datetime(payload.get("startTime")), to_datetime(payload.get("endTime"))
	latency = None
	if started_utc and ended_utc:
		latency = round((ended_utc - started_utc).total_seconds() * 1000, 1)
	elif _number(payload.get("response_time")) is not None:
		latency = round(_number(payload.get("response_time")) * 1000, 1)
	hidden = payload.get("hidden_params") if isinstance(payload.get("hidden_params"), dict) else {}
	error = payload.get("error_str")
	if not error and isinstance(payload.get("error_information"), dict):
		error = payload["error_information"].get("error_message")
	status = str(payload.get("status") or ("failure" if error else "success")).lower()

	record = {
		"call_id": call_id,
		"status": "Failed" if status.startswith("fail") or status == "error" else "Succeeded",
		"call_type": _text(payload.get("call_type")),
		"model": _text(payload.get("model")),
		"model_group": _text(payload.get("model_group")),
		"provider": _text(payload.get("custom_llm_provider") or hidden.get("custom_llm_provider")),
		"prompt_tokens": _number(payload.get("prompt_tokens"), int) or 0,
		"completion_tokens": _number(payload.get("completion_tokens"), int) or 0,
		"total_tokens": _number(payload.get("total_tokens"), int) or 0,
		"cost": _number(payload.get("response_cost")) or 0.0,
		"cache_hit": 1 if payload.get("cache_hit") else 0,
		"started_on": started,
		"ended_on": ended,
		"latency_ms": latency,
		"trace_id": _text(payload.get("trace_id") or metadata.get("trace_id")),
		"session_id": _text(
			payload.get("session_id")
			or metadata.get("session_id")
			or requester.get("session_id")
			or metadata.get("litellm_session_id")
		),
		"end_user": _text(payload.get("end_user") or metadata.get("user_api_key_end_user_id")),
		"key_alias": _text(metadata.get("user_api_key_alias")),
		"team": _text(metadata.get("user_api_key_team_alias") or metadata.get("user_api_key_team_id")),
		"machine_source": _text(_first(context, MACHINE_KEYS)),
		"workflow_run_id": _text(_first(context, RUN_KEYS)),
		"purpose": _text(_first(context, PURPOSE_KEYS)),
		"tags": ", ".join(tags)[:500] or None,
		"error": _text(error, 1000),
		"explicit_unit": explicit,
	}
	if not record["total_tokens"]:
		record["total_tokens"] = record["prompt_tokens"] + record["completion_tokens"]
	if store_text:
		record["prompt_text"] = _as_text(payload.get("messages"))
		record["response_text"] = _as_text(payload.get("response"))
	return record


def _as_text(value) -> str | None:
	if value in (None, "", [], {}):
		return None
	if isinstance(value, str):
		return value
	import json

	return json.dumps(value, default=str, ensure_ascii=False)


TRACE_URL_LENGTH = 1000


def trace_url(template: str | None, trace_id: str | None) -> str | None:
	"""The observability link for a trace, from a template such as
	``https://langfuse.example/project/p1/traces/{trace_id}``."""
	if not template or not trace_id or "{trace_id}" not in template:
		return None
	from urllib.parse import quote

	url = template.replace("{trace_id}", quote(trace_id, safe=""))
	# A link that does not fit the field is left out rather than cut, which would break it.
	return url if len(url) <= TRACE_URL_LENGTH else None


# The unit ledger ---------------------------------------------------------------------------------


def summarise_calls(calls) -> dict:
	"""Totals of a unit's AI calls, overall and per model."""
	calls = list(calls or [])
	by_model: dict[str, dict] = {}
	for call in calls:
		model = call.get("model") or "(unknown)"
		row = by_model.setdefault(model, {"model": model, "calls": 0, "tokens": 0, "cost": 0.0, "failed": 0})
		row["calls"] += 1
		row["tokens"] += int(call.get("total_tokens") or 0)
		row["cost"] += float(call.get("cost") or 0)
		row["failed"] += 1 if call.get("status") == "Failed" else 0
	latencies = [float(c["latency_ms"]) for c in calls if c.get("latency_ms") is not None]
	return {
		"calls": len(calls),
		"failed": sum(r["failed"] for r in by_model.values()),
		"prompt_tokens": sum(int(c.get("prompt_tokens") or 0) for c in calls),
		"completion_tokens": sum(int(c.get("completion_tokens") or 0) for c in calls),
		"total_tokens": sum(int(c.get("total_tokens") or 0) for c in calls),
		"cost": round(sum(float(c.get("cost") or 0) for c in calls), 6),
		"median_latency_ms": statistics.median(latencies) if latencies else None,
		"by_model": sorted(by_model.values(), key=lambda r: (-r["cost"], r["model"])),
	}


def judge_measurements(readings, limits: dict | None = None, spec: dict | None = None) -> list[dict]:
	"""One row per (machine, measurement) the unit has readings for.

	`readings` are mappings with machine, measurement_name, value and timestamp. `limits` maps
	(machine, measurement) to the control limits {"cl", "ucl", "lcl"} from the machine's own history
	(see foames.foames_mes.spc), so a unit is judged against how the process normally runs. `spec`
	maps a measurement name to {"lsl", "usl"} where specification limits are known. A reading on a
	limit is inside it, as in the SPC module."""
	limits, spec = limits or {}, spec or {}
	groups: dict[tuple[str, str], list[dict]] = {}
	for reading in readings or []:
		value = _number(reading.get("value"))
		if value is None:
			continue
		key = (reading.get("machine"), reading.get("measurement_name"))
		groups.setdefault(key, []).append({**reading, "value": value})
	rows = []
	for (machine, name), items in sorted(groups.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]))):
		values = [r["value"] for r in items]
		lim = limits.get((machine, name)) or {}
		ucl, lcl = lim.get("ucl"), lim.get("lcl")
		sl = spec.get(name) or {}
		usl, lsl = sl.get("usl"), sl.get("lsl")
		out_control = [
			r
			for r in items
			if (ucl is not None and r["value"] > ucl) or (lcl is not None and r["value"] < lcl)
		]
		out_spec = [
			r
			for r in items
			if (usl is not None and r["value"] > usl) or (lsl is not None and r["value"] < lsl)
		]
		rows.append(
			{
				"machine": machine,
				"measurement": name,
				"n": len(values),
				"mean": statistics.fmean(values),
				"minimum": min(values),
				"maximum": max(values),
				"cl": lim.get("cl"),
				"ucl": ucl,
				"lcl": lcl,
				"lsl": lsl,
				"usl": usl,
				"out_of_control": len(out_control),
				"out_of_spec": len(out_spec),
				"limits_known": bool(lim),
				"verdict": _verdict(bool(lim), bool(sl), out_control, out_spec),
			}
		)
	return rows


def _verdict(has_limits: bool, has_spec: bool, out_control, out_spec) -> str:
	if out_spec:
		return "Out of spec"
	if out_control:
		return "Out of control"
	if has_limits or has_spec:
		return "In control"
	return "No limits"


def unit_ledger(calls, readings, limits=None, spec=None) -> dict:
	"""Everything FoaMES knows about one unit's AI use and metrology, summarised."""
	measurements = judge_measurements(readings, limits, spec)
	return {
		"ai": summarise_calls(calls),
		"measurements": measurements,
		"readings": sum(row["n"] for row in measurements),
		"out_of_spec": sum(row["out_of_spec"] for row in measurements),
		"out_of_control": sum(row["out_of_control"] for row in measurements),
	}
