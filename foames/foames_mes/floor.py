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

"""The floor snapshot: one plain dict describing the plant right now.

The visual floor page renders it, the built-in rules read it, and external agents fetch it
through the API. Everything an agent needs to reason about the floor is in here, so an agent
never has to query DocTypes one by one.

Other apps add their own sections through the `foames_floor_snapshot_extensions` hook: each
dotted path is called with the snapshot dict, the start of the window and the current time, and
adds keys to the dict in place.

A snapshot read for a person or an agent (`for_user=True`, as the API, the Floor View page and the
MCP tool read it) holds only what that reader may see: the machines their role and user permissions
allow, the sections of DocTypes they may read, and no row about another machine. Extensions find the
reader's machines in `snapshot["scope"]["machines"]` (None for a system read) and must keep to them;
whatever they add is scrubbed of other machines afterwards all the same. The snapshot is built fresh
on every call and never cached, so one reader's scope cannot reach another.
"""

import frappe
from frappe.query_builder.functions import Sum
from frappe.utils import add_days, cint, get_datetime, now_datetime

from foames.foames_kernel import record_scope
from foames.foames_mes.counters import minutes_between
from foames.foames_mes.doctype.andon_call.andon_call import open_andon_calls
from foames.foames_mes.doctype.recognition.recognition import floor_recognitions
from foames.foames_mes.doctype.shift_pattern.shift_pattern import load_pattern
from foames.foames_mes.doctype.work_instruction_run.work_instruction_run import active_runs
from foames.foames_mes.shifts import window_at

MACHINE_FIELDS = [
	"name",
	"title",
	"status",
	"last_seen",
	"last_count_at",
	"machine_type",
	"ecl",
	"ideal_cycle_seconds",
	"current_job_reference",
	"current_job_since",
	"shift_pattern",
]
SUGGESTION_FIELDS = ["name", "title", "category", "severity", "agent", "reference_doctype", "reference_name"]

# Largest page of machines one snapshot read returns; agents page with offset/limit beyond it.
MAX_PAGE_MACHINES = 1000
# The page the API returns when the caller names no limit. System reads (the scheduler's rules)
# call floor_snapshot() directly and still see the whole floor.
DEFAULT_PAGE_MACHINES = 200


def _reader(for_user: bool):
	"""(list function, may-read check) for a system read or a read on behalf of the session user."""
	if not for_user:
		return frappe.get_all, lambda doctype: True

	def list_for_user(doctype, **kwargs):
		kwargs.setdefault("limit_page_length", 0)
		return frappe.get_list(doctype, **kwargs)

	return list_for_user, lambda doctype: bool(frappe.has_permission(doctype, "read"))


def floor_snapshot(days: int = 1, for_user: bool = False, offset: int = 0, limit: int | None = None) -> dict:
	"""The plant now. A system read (the scheduler's rules) sees every machine; `for_user=True`
	scopes it to what the session user may read.

	`offset` and `limit` page through the machines (ordered by name, at most MAX_PAGE_MACHINES per
	page; no limit returns the whole floor, which only system reads use); `total_machines` always
	reports the whole in-scope floor and `next_offset` the offset of the next page, or None after the
	last one. The alert sections
	(andon_calls, work_instruction_runs, recognitions, open_suggestions, external_references) stay
	floor-wide, and `downtime_by_machine` covers the page's machines. The per-machine work — counts,
	latest OEE, downtime — runs as a fixed number of batched queries however many machines there are.
	"""
	now = now_datetime()
	since = add_days(now, -days)
	list_of, may_read = _reader(for_user)
	floor = list_of("Machine", filters={"disabled": 0}, fields=MACHINE_FIELDS, order_by="name")
	allowed = {m.name for m in floor} if for_user else None
	offset = max(cint(offset), 0)
	limit = cint(limit)
	machines = floor[offset : offset + min(limit, MAX_PAGE_MACHINES)] if 0 < limit else floor[offset:]
	names = [m.name for m in machines]
	jobs, andon, runs = _machine_feeds(machines, list_of, may_read, allowed, for_user, now)
	read_counts = may_read("Machine Event")
	read_oee = may_read("OEE Period")
	counts = counts_since_many(names, since) if read_counts else {}
	oee = latest_oee_many(names, list_of) if read_oee else {}
	machines = _enrich_machines(machines, jobs, _by_machine(andon), _by_machine(runs), counts, oee, now)
	downtime = _downtime_by_machine(machines, since, now, may_read, for_user)
	sections = _alert_sections(list_of, may_read, allowed, now)
	end = offset + len(machines)
	snapshot = {
		"as_of": now,
		"total_machines": len(floor),
		"offset": offset,
		"next_offset": end if end < len(floor) else None,
		"scope": {
			"user": frappe.session.user if for_user else None,
			"machines": sorted(allowed) if allowed is not None else None,
		},
		"machines": machines,
		"downtime_by_machine": downtime,
		"andon_calls": andon,
		"work_instruction_runs": runs,
		**sections,
	}
	for extension in frappe.get_hooks("foames_floor_snapshot_extensions") or []:
		frappe.get_attr(extension)(snapshot, since, now)
	return record_scope.scrub(snapshot, allowed) if for_user else snapshot


def _machine_feeds(machines, list_of, may_read, allowed, for_user, now):
	"""The current-job map, open andon calls and active runs the snapshot reads: jobs and runs
	feed the machine rows, andon calls and runs also appear as floor-wide alert sections."""
	jobs = (
		current_jobs([m.current_job_reference for m in machines if m.current_job_reference], list_of)
		if may_read("External Reference")
		else {}
	)
	andon = record_scope.filter_rows(open_andon_calls(now), allowed) if may_read("Andon Call") else []
	runs = (
		record_scope.filter_rows(active_runs(now, for_user=for_user), allowed)
		if may_read("Work Instruction Run")
		else []
	)
	if for_user:
		# Andon calls come from a query that skips permissions; keep the calls the reader may open.
		andon = _readable_rows("Andon Call", andon)
	return jobs, andon, runs


def _alert_sections(list_of, may_read, allowed, now) -> dict:
	"""The floor-wide alert sections: missing ERP references, open suggestions and recent
	recognitions, each empty when the reader may not read its DocType."""
	references = (
		list_of(
			"External Reference",
			filters={"status": "Missing"},
			fields=["name", "reference_type", "external_id", "status"],
		)
		if may_read("External Reference")
		else []
	)
	suggestions = (
		record_scope.filter_rows(
			list_of("Agent Suggestion", filters={"status": "Open"}, fields=SUGGESTION_FIELDS), allowed
		)
		if may_read("Agent Suggestion")
		else []
	)
	return {
		"external_references": references,
		# Recent thanks to people and teams. Private ones and people who opted out never appear.
		"recognitions": record_scope.filter_rows(floor_recognitions(now), allowed)
		if frappe.has_permission("Recognition", "read")
		else [],
		"open_suggestions": suggestions,
	}


def _enrich_machines(machines, jobs, andon_by_machine, runs_by_machine, counts, oee, now):
	"""Attach the per-machine detail (job, shift, andon calls, runs, counts, OEE, minutes since the
	last count) to each machine row, in place."""
	for m in machines:
		reference = m.pop("current_job_reference")
		# A reader who may not read External References still sees that a job is set, which the
		# Machine record itself shows, but not the ERP record behind it.
		m["current_job"] = jobs.get(reference) or ({"reference": reference} if reference else None)
		if m["current_job"]:
			m["current_job"]["since"] = m.current_job_since
		m.pop("current_job_since")
		m["shift"] = current_shift(m.pop("shift_pattern"), now)
		m["ecl"] = int(m.ecl) if m.ecl else None
		m["andon"] = andon_by_machine.get(m.name, [])
		m["work_instruction_runs"] = runs_by_machine.get(m.name, [])
		# Measured from the machine's latest count ever (kept on the Machine by event processing), not
		# only inside the window, so a machine that counted yesterday and reports Running without
		# counting today is still caught by the rules.
		last_count_at = m.pop("last_count_at")
		m["minutes_since_count"] = (
			minutes_between(get_datetime(last_count_at), now) if last_count_at else None
		)
		m["counts"] = counts.get(m.name, {})
		m["oee_today"] = oee.get(m.name)
	return machines


def _downtime_by_machine(machines, since, now, may_read, for_user) -> list:
	"""downtime_by_machine rows for the page's machines; empty when the reader may not read
	Downtime Record."""
	if not may_read("Downtime Record"):
		return []
	period = f"{since:%Y-%m-%d} to {now:%Y-%m-%d}"
	by_machine = downtime_by_reason_many(
		[m.name for m in machines], since, now, ignore_permissions=not for_user
	)
	downtime = []
	for m in machines:
		by_reason = by_machine.get(m.name, {})
		classified = {reason: minutes for reason, minutes in by_reason.items() if reason}
		if classified:
			top_reason, top_minutes = max(classified.items(), key=lambda item: item[1])
			downtime.append(
				{
					"machine": m.name,
					"period": period,
					"total_minutes": sum(by_reason.values()),
					"unclassified_minutes": by_reason.get(None, 0),
					"top_reason": top_reason,
					"top_minutes": top_minutes,
				}
			)
	return downtime


def _readable_rows(doctype: str, rows: list) -> list:
	from foames.foames_kernel.access import readable

	allowed = set(readable(doctype, [r.name for r in rows]))
	return [r for r in rows if r.name in allowed]


def _by_machine(rows: list) -> dict[str, list]:
	"""Group snapshot rows (Andon Calls, Work Instruction Runs) by their machine, once, instead of
	scanning the whole list for every machine."""
	grouped: dict[str, list] = {}
	for row in rows:
		grouped.setdefault(row.machine, []).append(row)
	return grouped


def latest_oee_many(machines: list[str], list_of=frappe.get_all) -> dict[str, dict]:
	"""machine -> {oee, availability, performance, quality} of its latest OEE Period, however many
	machines there are: one window-function query picks each machine's newest period (an `in` pair
	of machines and times would return every period sitting at any machine's latest timestamp),
	then one `list_of` name check keeps only the periods the caller may see."""
	if not machines:
		return {}
	rows = frappe.db.sql(
		"""
		SELECT `name`, `machine`, `oee`, `availability`, `performance`, `quality`
		FROM (
			SELECT `name`, `machine`, `from_time`, `oee`, `availability`, `performance`, `quality`,
				ROW_NUMBER() OVER (PARTITION BY `machine` ORDER BY `from_time` DESC) AS `_rn`
			FROM `tabOEE Period`
			WHERE `machine` IN %s
		) `latest_periods`
		WHERE `_rn` = 1
		""",
		(machines,),
		as_dict=True,
	)
	if not rows:
		return {}
	visible = set(
		list_of(
			"OEE Period",
			filters={"name": ("in", [r.name for r in rows])},
			pluck="name",
			limit_page_length=0,
		)
	)
	out: dict[str, dict] = {}
	for r in rows:
		if r.name in visible:
			out[r.machine] = {
				"oee": r.oee,
				"availability": r.availability,
				"performance": r.performance,
				"quality": r.quality,
			}
	return out


def latest_oee(machine: str, list_of=frappe.get_all) -> dict | None:
	"""The machine's latest OEE Period: oee, availability, performance and quality."""
	return latest_oee_many([machine], list_of).get(machine)


def current_shift(pattern: str | None, now) -> dict | None:
	"""{name, start, end} of the pattern's shift running at `now`, or None when the machine has no
	pattern or is off shift."""
	if not pattern:
		return None
	shifts, holidays = load_pattern(pattern)
	window = window_at(now, shifts, holidays)
	if not window:
		return None
	return {"name": window.shift, "start": window.start, "end": window.end}


def current_jobs(references: list[str], list_of=frappe.get_all) -> dict[str, dict]:
	"""External Reference name -> {reference, erp_system, external_id, label, status} for the jobs
	machines are working on."""
	if not references:
		return {}
	return {
		r.name: {
			"reference": r.name,
			"erp_system": r.erp_system,
			"external_id": r.external_id,
			"label": r.label,
			"status": r.status,
		}
		for r in list_of(
			"External Reference",
			filters={"name": ("in", references)},
			fields=["name", "erp_system", "external_id", "label", "status"],
		)
	}


def downtime_by_reason_many(
	machines: list[str], since, until, ignore_permissions: bool = True
) -> dict[str, dict[str | None, float]]:
	"""{machine: {reason: minutes}} for the whole set inside [since, until), counting the part of
	each record that overlaps the window. Open downtime counts up to `until`. Downtime with no
	reason assigned yet is returned under the key None, so shares are computed over all downtime,
	not only the classified part. One query for every machine; machines without downtime in the
	window are absent.

	The snapshot and the rules read every record. A read on behalf of a user (the MCP tools) passes
	`ignore_permissions=False`, so that user's role and user permissions filter the records."""
	if not machines:
		return {}
	rows = frappe.get_list(
		"Downtime Record",
		filters=[
			["machine", "in", machines],
			["start_time", "<", until],
		],
		or_filters=[["end_time", "is", "not set"], ["end_time", ">=", since]],
		fields=["machine", "reason", "start_time", "end_time"],
		ignore_permissions=ignore_permissions,
		limit_page_length=0,
	)
	by_machine: dict[str, dict[str | None, float]] = {}
	for r in rows:
		start = max(get_datetime(r.start_time), since)
		end = min(get_datetime(r.end_time), until) if r.end_time else until
		if end <= start:
			continue
		reasons = by_machine.setdefault(r.machine, {})
		reasons[r.reason] = reasons.get(r.reason, 0) + minutes_between(start, end)
	return by_machine


def downtime_by_reason(
	machine: str, since, until, ignore_permissions: bool = True
) -> dict[str | None, float]:
	"""Minutes of downtime per reason inside [since, until) for one machine; see
	downtime_by_reason_many."""
	return downtime_by_reason_many([machine], since, until, ignore_permissions).get(machine, {})


def counts_since_many(machines: list[str], since) -> dict[str, dict[str, float]]:
	"""{machine: {counter name: delta total}} since `since`, for example
	{"press-1": {"good": 120, "scrap": 3}}, summed in one grouped query however many machines
	there are. Machines without count events in the window are absent."""
	if not machines:
		return {}
	event = frappe.qb.DocType("Machine Event")
	rows = (
		frappe.qb.from_(event)
		.select(event.machine, event.counter_name, Sum(event.delta).as_("total"))
		.where(event.machine.isin(machines) & (event.event_type == "Count") & (event.timestamp >= since))
		.groupby(event.machine, event.counter_name)
		.run(as_dict=True)
	)
	counts: dict[str, dict[str, float]] = {}
	for r in rows:
		counts.setdefault(r.machine, {})[r.counter_name] = r.total or 0
	return counts


def counts_since(machine: str, since) -> dict[str, float]:
	"""Counter deltas per counter name since `since`, for example {"good": 120, "scrap": 3}."""
	return counts_since_many([machine], since).get(machine, {})


def collect_findings(snapshot: dict) -> list[dict]:
	"""The built-in rules plus every rule registered through the `foames_suggestion_rules` hook."""
	from foames.foames_mes.suggestions import all_rules
	from foames.foames_mes.work_instructions import stalled_runs

	findings = all_rules(snapshot)
	findings.extend(stalled_runs(snapshot))
	findings.extend(_spc_findings())
	for rule in frappe.get_hooks("foames_suggestion_rules") or []:
		findings.extend(frappe.get_attr(rule)(snapshot))
	return findings


def _spc_findings() -> list[dict]:
	"""Control chart signals on recent Measurement events; a failure here never stops the other rules."""
	from foames.foames_mes.spc_monitor import spc_findings

	try:
		return spc_findings()
	except Exception:
		frappe.log_error(title="FoaMES SPC rules", message=frappe.get_traceback())
		return []
