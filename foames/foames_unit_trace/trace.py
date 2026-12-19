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


"""Recording AI calls against produced units, and reading a unit's trace, on a Frappe site.

The rules (which unit a call or reading belongs to, how a unit is judged) are in units.py; this
module reads and writes the records. See docs/unit-trace.md.
"""

from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, get_datetime

from foames.foames_mes.doctype.machine.machine import get_machine_by_source
from foames.foames_unit_trace import units

MAX_BATCH = 500
CALL_FIELDS = [
	"name",
	"call_id",
	"status",
	"started_on",
	"latency_ms",
	"model",
	"provider",
	"machine",
	"unit_resolution",
	"prompt_tokens",
	"completion_tokens",
	"total_tokens",
	"cost",
	"trace_id",
	"trace_url",
	"session_id",
	"workflow_run_id",
	"purpose",
	"key_alias",
]
DEFAULTS = {
	"store_message_text": 0,
	"resolve_by_machine": 1,
	"trace_url_template": None,
	"baseline_days": 30,
	"minimum_baseline_readings": 20,
}


def settings() -> frappe._dict:
	"""Unit Trace Settings with defaults. A Single stores every value as text, so a cleared check
	reads "0"; numbers and checks are cast here so callers can test them directly."""
	values = frappe.db.get_singles_dict("Unit Trace Settings")
	conf = frappe._dict(
		{
			key: values.get(key) if values.get(key) not in (None, "") else default
			for key, default in DEFAULTS.items()
		}
	)
	for key, default in DEFAULTS.items():
		if isinstance(default, int):
			conf[key] = cint(conf[key])
	return conf


# Resolution --------------------------------------------------------------------------------------


def session_unit(session_id: str | None) -> tuple[str, str] | None:
	if not session_id:
		return None
	row = frappe.db.get_value("AI Session Link", {"session_id": session_id}, ["unit_type", "unit_id"])
	return (row[0], row[1]) if row else None


def machine_units(machine: str | None, at) -> list[tuple[str, str]]:
	"""The units on a machine at a moment, from its Unit Visits."""
	at = get_datetime(at) if at else None
	if not machine or not at:
		return []
	visit = frappe.qb.DocType("Unit Visit")
	rows = (
		frappe.qb.from_(visit)
		.select(visit.machine, visit.unit_type, visit.unit_id, visit.started_on, visit.ended_on)
		.where(
			(visit.machine == machine)
			& (visit.started_on <= at)
			& (visit.ended_on.isnull() | (visit.ended_on > at))
		)
		.run(as_dict=True)
	)
	return units.units_on_machine(rows, machine, at)


# AI calls ----------------------------------------------------------------------------------------


def record_ai_calls(entries) -> dict:
	"""Record a batch of gateway log entries. A repeated call id is a duplicate, not an error, so a
	gateway may retry a batch safely. Returns the accepted record names and why the rest were not."""
	if not isinstance(entries, list):
		entries = [entries]
	if len(entries) > MAX_BATCH:
		frappe.throw(_("Send at most {0} calls at a time").format(MAX_BATCH))
	from foames.foames_mes.api import site_timezone

	conf, tz = settings(), site_timezone()
	accepted, duplicates, rejected = [], [], []
	sessions: set[str] = set()
	for entry in entries:
		try:
			fields = units.ai_call_from_gateway(entry, store_text=bool(conf.store_message_text), tz=tz)
		except (ValueError, OverflowError, units.UnitError) as e:
			rejected.append({"id": entry.get("id") if isinstance(entry, dict) else None, "reason": str(e)})
			continue
		if frappe.db.exists("AI Call Record", {"call_id": fields["call_id"]}):
			duplicates.append(fields["call_id"])
			continue
		accepted.append(_insert_call(fields, conf))
		if fields.get("session_id"):
			sessions.add(fields["session_id"])
	if sessions:
		# A link saved concurrently may not be visible to this request's snapshot; check again
		# from a fresh transaction once these calls are committed.
		frappe.enqueue(
			"foames.foames_unit_trace.trace.relink_sessions_job",
			session_ids=sorted(sessions),
			queue="short",
			enqueue_after_commit=True,
		)
	return {"accepted": accepted, "duplicates": duplicates, "rejected": rejected}


def _insert_call(fields: dict, conf) -> str:
	explicit = fields.pop("explicit_unit")
	source = fields.pop("machine_source")
	machine = get_machine_by_source(source) if source else None
	at = fields.get("started_on")
	on_machine = machine_units(machine, at) if conf.resolve_by_machine else []
	unit_type, unit_id, resolution = units.resolve_unit(
		explicit, session_unit(fields.get("session_id")), on_machine
	)
	doc = frappe.get_doc(
		{
			"doctype": "AI Call Record",
			**fields,
			"machine": machine,
			"unit_type": unit_type,
			"unit_id": unit_id,
			"unit_resolution": resolution,
			"trace_url": units.trace_url(conf.trace_url_template, fields.get("trace_id")),
		}
	)
	try:
		doc.insert(ignore_permissions=True)
	except (frappe.DuplicateEntryError, frappe.UniqueValidationError):
		# Another worker recorded the same call between the check and the insert.
		return frappe.db.get_value("AI Call Record", {"call_id": fields["call_id"]})
	return doc.name


def relink_sessions(session_ids: list[str]) -> None:
	"""Tie calls to a session link saved while they were being recorded.

	Runs as a job after the intake commits, so it reads links committed by any request, including
	one whose backfill ran before these calls existed. The link row is read with a lock, so a link
	being saved at the same time either finishes first (and this job applies its unit) or waits
	for this job and then applies its own backfill over it. Either order ends on the latest link."""
	from foames.foames_unit_trace.doctype.ai_session_link.ai_session_link import relink_calls

	for session_id in session_ids:
		row = frappe.db.get_value(
			"AI Session Link",
			{"session_id": session_id},
			["unit_type", "unit_id", "unit_key"],
			for_update=True,
		)
		if row:
			relink_calls(session_id, *row)


def relink_sessions_job(session_ids: list[str]) -> None:
	"""The queued form of relink_sessions: each session runs in its own fresh transaction, so the
	locking read has no earlier snapshot behind it (MariaDB 11.8 snapshot isolation refuses a
	locking read of a row changed after the snapshot)."""
	for session_id in session_ids:
		frappe.db.commit()  # nosemgrep
		relink_sessions([session_id])
	frappe.db.commit()  # nosemgrep


# Unit visits -------------------------------------------------------------------------------------


def start_visit(unit_type, unit_id, machine, at=None, job_reference=None, note=None) -> str:
	doc = frappe.get_doc(
		{
			"doctype": "Unit Visit",
			"unit_type": unit_type,
			"unit_id": unit_id,
			"machine": machine,
			"started_on": get_datetime(at) if at else frappe.utils.now_datetime(),
			"job_reference": job_reference,
			"note": note,
		}
	)
	doc.insert()
	return doc.name


def end_visit(unit_type, unit_id, machine=None, at=None) -> list[str]:
	"""End the unit's open visits (on one machine, or on every machine). Returns the visits ended."""
	key = units.unit_key(unit_type, unit_id)
	filters = {"unit_key": key, "ended_on": ("is", "not set")}
	if machine:
		filters["machine"] = machine
	ended = []
	for name in frappe.get_list("Unit Visit", filters=filters, pluck="name"):
		doc = frappe.get_doc("Unit Visit", name)
		doc.ended_on = get_datetime(at) if at else frappe.utils.now_datetime()
		doc.save()
		ended.append(name)
	return ended


def link_session(session_id: str, unit_type, unit_id, note=None) -> str:
	"""Link a conversation or agent session to a unit, creating or moving the link."""
	session_id = (session_id or "").strip()
	name = frappe.db.get_value("AI Session Link", {"session_id": session_id})
	doc = (
		frappe.get_doc("AI Session Link", name)
		if name
		else frappe.new_doc("AI Session Link").update({"session_id": session_id})
	)
	doc.update({"unit_type": unit_type, "unit_id": unit_id, "note": note or doc.get("note")})
	doc.save()
	return doc.name


# The trace of one unit ---------------------------------------------------------------------------


def unit_readings(key: str, visits: list[dict], limit: int) -> list[dict]:
	"""Measurements that name the unit, and those taken on a machine while the unit was on it.
	Only what the user may read is returned."""
	fields = ["name", "machine", "measurement_name", "value", "timestamp", "unit_key"]
	rows = {
		r.name: r
		for r in frappe.get_list(
			"Machine Event",
			filters={"event_type": "Measurement", "unit_key": key},
			fields=fields,
			order_by="timestamp asc",
			limit_page_length=limit,
		)
	}
	for visit in visits:
		# A reading that names another unit is that unit's, even on a shared machine.
		filters = [
			["Machine Event", "event_type", "=", "Measurement"],
			["Machine Event", "machine", "=", visit.machine],
			["Machine Event", "timestamp", ">=", visit.started_on],
		]
		if visit.ended_on:
			filters.append(["Machine Event", "timestamp", "<", visit.ended_on])
		owned_by = [
			["Machine Event", "unit_key", "is", "not set"],
			["Machine Event", "unit_key", "=", key],
		]
		for r in frappe.get_list(
			"Machine Event",
			filters=filters,
			or_filters=owned_by,
			fields=fields,
			order_by="timestamp asc",
			limit_page_length=limit,
		):
			rows.setdefault(r.name, r)
	return sorted(rows.values(), key=lambda r: (get_datetime(r.timestamp), r.name))[:limit]


def control_limits(readings: list[dict], conf) -> dict:
	"""I-MR control limits for each machine measurement in `readings`, from the machine's readings
	in the baseline window before the unit's first reading of it (Phase II, as in SPC)."""
	from foames.foames_mes.spc import imr_chart
	from foames.foames_mes.spc_monitor import measurement_series

	first: dict[tuple, object] = {}
	for r in readings:
		key = (r.machine, r.measurement_name)
		ts = get_datetime(r.timestamp)
		if key not in first or ts < first[key]:
			first[key] = ts
	limits = {}
	minimum = max(int(conf.minimum_baseline_readings or 0), 2)
	for (machine, name), until in first.items():
		since = until - timedelta(days=int(conf.baseline_days or 0))
		values = [v for _, v in measurement_series(machine, name, since, until)]
		if len(values) < minimum:
			continue
		chart = imr_chart(values)["individuals"]
		limits[(machine, name)] = {
			"cl": chart["cl"],
			"ucl": chart["ucl"],
			"lcl": chart["lcl"],
			"baseline": len(values),
		}
	return limits


def unit_trace(unit_type, unit_id, limit: int = 200) -> dict:
	key = units.unit_key(unit_type, unit_id)
	limit = max(1, min(int(limit or 200), 1000))
	conf = settings()
	# One row past the limit shows whether anything was left out.
	visits = frappe.get_list(
		"Unit Visit",
		filters={"unit_key": key},
		fields=["name", "machine", "started_on", "ended_on", "job_reference"],
		order_by="started_on asc",
		limit_page_length=limit + 1,
	)
	calls = frappe.get_list(
		"AI Call Record",
		filters={"unit_key": key},
		fields=CALL_FIELDS,
		order_by="started_on asc",
		limit_page_length=limit + 1,
	)
	truncated = len(visits) > limit or len(calls) > limit
	visits, calls = visits[:limit], calls[:limit]
	readings = unit_readings(key, visits, limit + 1)
	truncated = truncated or len(readings) > limit
	readings = readings[:limit]
	ledger = units.unit_ledger(calls, readings, control_limits(readings, conf))
	unit_type, unit_id = units.parse_unit_key(key)
	return {
		"unit": {"type": unit_type, "id": unit_id, "key": key},
		"visits": visits,
		"ai_calls": calls,
		"ledger": ledger,
		"truncated": truncated,
	}
