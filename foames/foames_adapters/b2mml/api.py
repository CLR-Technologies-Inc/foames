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


"""Whitelisted B2MML import and export: the open ISA-95 connector of FoaMES.

**Export** writes one information type (equipment, material, personnel, process segments or an
operations schedule) as B2MML from the records the caller may read. **Import** reads a B2MML
document and, by default, only reports what it would do. With `apply=1` it creates or updates
Machines from work-unit equipment and creates a Draft Production Schedule from an operations
schedule; both need the caller's create or write permission. Material, personnel and process segment
objects go to the apps registered under the `foames_b2mml_import` hook (an ERP adapter, for example),
because items, batches and people live in the ERP and the user directory, not in the FoaMES core.

Nothing here writes to an ERP or to a machine.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import add_days, cint, get_datetime, now_datetime

from foames.foames_adapters.b2mml import b2mml, mapping
from foames.foames_adapters.b2mml.isa95 import Isa95Document
from foames.foames_kernel.access import require_read
from foames.foames_mes.doctype.production_schedule.production_schedule import MAX_HORIZON_DAYS

MAX_ROWS = 10_000
PERSONNEL_ROLE = "System Manager"
# Who may preview or apply an import, as the wiki states; DocType checks still apply on top.
IMPORT_ROLES = ("System Manager", "FoaMES Engineer")
AUTHORITATIVE_MACHINE_FIELDS = ("line",)
MACHINE_FIELDS = [
	"name",
	"title",
	"line",
	"machine_type",
	"asset_reference",
	*(fieldname for fieldname, _prop, _uom in mapping.MACHINE_PROPERTIES),
]


def _zone():
	return ZoneInfo(frappe.utils.get_system_timezone())


@frappe.whitelist()
def export_b2mml(  # skipcq: TYP-003 — ends in frappe.throw, which raises
	information: str = "equipment",
	verb: str | None = "Sync",
	schedule: str | None = None,
	line: str | None = None,
) -> str:
	"""One information type as B2MML XML text.

	`information`: equipment, material, personnel, process_segment or operations_schedule.
	`verb`: Sync (default), Process, Show, ... or empty for the bare data element.
	`schedule`: the Production Schedule to export (default: the latest published one).
	`line`: only the machines (and their process segments) of this line."""
	information = (information or "").strip()
	if information not in b2mml.INFORMATION_TYPES:
		frappe.throw(_("Information must be one of {0}").format(", ".join(b2mml.INFORMATION_TYPES)))
	doc = build_document(information, line=line, schedule=schedule)
	try:
		return b2mml.to_b2mml(doc, information, verb=(verb or "").strip() or None)
	except ValueError as error:
		frappe.throw(_("B2MML export refused: {0}").format(str(error)))


def build_document(information: str, line: str | None = None, schedule: str | None = None) -> Isa95Document:
	"""The ISA-95 objects export_b2mml would write, for code inside the bench."""
	builders = {
		"equipment": _equipment,
		"material": _material,
		"personnel": _personnel,
		"process_segment": _process_segments,
		"operations_schedule": _operations_schedule,
	}
	return builders[information](line, schedule)


def _capped(doctype: str, rows: list) -> list:
	"""Rows read with a limit of MAX_ROWS + 1: more than MAX_ROWS refuses the export, so a document
	never goes out partial."""
	if len(rows) > MAX_ROWS:
		frappe.throw(
			_("B2MML export refused: more than {0} {1} records; export one line at a time").format(
				MAX_ROWS, _(doctype)
			)
		)
	return rows


def _machines(line: str | None) -> list[dict]:
	frappe.has_permission("Machine", "read", throw=True)
	filters: dict[str, object] = {"disabled": 0}
	if line:
		filters["line"] = line
	return _capped(
		"Machine",
		frappe.get_list("Machine", filters=filters, fields=MACHINE_FIELDS, limit_page_length=MAX_ROWS + 1),
	)


def _external_ids(names: Iterable[str | None]) -> dict[str, str]:
	"""External Reference name -> the ERP's own identifier, for the references the caller may read."""
	wanted = [str(n) for n in dict.fromkeys(names) if n]
	if not wanted or not frappe.has_permission("External Reference", "read"):
		return {}
	rows = frappe.get_list(
		"External Reference",
		filters={"name": ("in", wanted)},
		fields=["name", "external_id"],
		limit_page_length=len(wanted),
	)
	return {row.name: row.external_id for row in rows}


def _equipment(line: str | None = None, _schedule: str | None = None) -> Isa95Document:
	machines = _machines(line)
	assets = _external_ids([m.get("asset_reference") for m in machines])
	return mapping.equipment_from_machines([dict(m) for m in machines], assets)


def _material(line: str | None = None, _schedule: str | None = None) -> Isa95Document:
	def rows(doctype, fields, filters=None, or_filters=None):
		if not frappe.has_permission(doctype, "read"):
			return []
		found = frappe.get_list(
			doctype,
			filters=filters or {},
			or_filters=or_filters,
			fields=fields,
			limit_page_length=MAX_ROWS + 1,
		)
		return [dict(r) for r in _capped(doctype, found)]

	entry_filters: dict[str, object] = {"status": ("in", list(mapping.OPEN_QUEUE_STATUSES))}
	entry_or_filters = None
	bin_filters: dict[str, object] = {"disabled": 0}
	if line:
		machines = [m.name for m in _machines(line)] or [""]
		# An entry belongs to the line by its own machine or by the machine of its queue.
		queues = frappe.get_all(
			"Material Queue", filters={"machine": ("in", machines)}, pluck="name", limit_page_length=0
		)
		entry_or_filters = {"machine": ("in", machines), "queue": ("in", queues or [""])}
		bin_filters["line"] = line
	entries = rows(
		"Material Queue Entry",
		["item", "batch", "quantity", "uom", "status", "queue", "machine", "material_profile"],
		entry_filters,
		entry_or_filters,
	)
	bins = rows("Lineside Bin", ["item", "uom", "line"], bin_filters)
	profile_filters = None
	item_filters: dict[str, object] = {"reference_type": "Item"}
	if line:
		# A line-scoped export reads only the classes and items that line uses: a profile by its
		# item, or a family profile by the entries that name it.
		used = sorted({(r.get("item") or "").strip() for r in (*entries, *bins)} - {""}) or [""]
		named = sorted({r.get("material_profile") for r in entries} - {None, ""}) or [""]
		profile_filters = {"item": ("in", used), "name": ("in", named)}
		item_filters["external_id"] = ("in", used)
	profiles = rows(
		"Material Handling Profile",
		["name", "title", "item", *(f for f, _p, _u in mapping.PROFILE_PROPERTIES)],
		None,
		profile_filters,
	)
	items = rows("External Reference", ["external_id", "label"], item_filters)
	if not (profiles or items or entries or bins) and not any(
		frappe.has_permission(d, "read")
		for d in ("Material Handling Profile", "External Reference", "Material Queue Entry", "Lineside Bin")
	):
		frappe.throw(_("You may not read any material records"), frappe.PermissionError)
	return mapping.material_from_site(profiles, items, entries, bins)


def _personnel(_line: str | None = None, _schedule: str | None = None) -> Isa95Document:
	# Person records name users; only a System Manager exports them.
	frappe.only_for(PERSONNEL_ROLE)
	roles = sorted(
		frappe.get_all("Role", filters={"name": ("like", "FoaMES %"), "disabled": 0}, pluck="name")
	)
	assignments = frappe.get_all(
		"Has Role",
		filters={"parenttype": "User", "role": ("in", roles or [""])},
		fields=["parent", "role"],
		limit_page_length=0,
	)
	by_user: dict[str, list[str]] = {}
	for row in assignments:
		by_user.setdefault(row.parent, []).append(row.role)
	users = frappe.get_all(
		"User",
		filters={"name": ("in", list(by_user) or [""]), "enabled": 1},
		fields=["name", "full_name"],
		limit_page_length=0,
	)
	return mapping.personnel_from_site(
		roles,
		[{"name": u.name, "full_name": u.full_name, "roles": sorted(by_user.get(u.name, []))} for u in users],
	)


def _process_segments(line: str | None = None, _schedule: str | None = None) -> Isa95Document:
	frappe.has_permission("Cycle Time Standard", "read", throw=True)
	filters: dict[str, object] = {"disabled": 0}
	if line:
		filters["machine"] = ("in", [m.name for m in _machines(line)] or [""])
	standards = frappe.get_list(
		"Cycle Time Standard",
		filters=filters,
		fields=[
			"name",
			"title",
			"machine",
			"item_reference",
			"machines_per_operator",
			*(f for f, _p, _u in mapping.STANDARD_PARAMETERS),
		],
		limit_page_length=MAX_ROWS,
	)
	items = _external_ids([s.get("item_reference") for s in standards])
	return mapping.process_segments_from_standards([dict(s) for s in standards], items)


def _operations_schedule(line: str | None = None, schedule: str | None = None) -> Isa95Document:
	frappe.has_permission("Production Schedule", "read", throw=True)
	if not schedule:
		filters = {"status": "Published"}
		if line:
			filters["line"] = line
		found = frappe.get_list(
			"Production Schedule",
			filters=filters,
			pluck="name",
			order_by="published_on desc",
			limit_page_length=1,
		)
		if not found:
			frappe.throw(_("No published Production Schedule; name one with `schedule`"))
		schedule = found[0]
	require_read("Production Schedule", schedule)
	doc = frappe.get_doc("Production Schedule", schedule)
	jobs = [row.as_dict() for row in doc.jobs]
	scheduled = []
	if frappe.has_permission("Scheduled Operation", "read"):
		scheduled = [
			dict(r)
			for r in frappe.get_list(
				"Scheduled Operation",
				filters={"production_schedule": schedule},
				fields=[
					"job",
					"operation",
					"sequence",
					"machine",
					"start_time",
					"end_time",
					"status",
					"setup_minutes",
					"run_minutes",
				],
				limit_page_length=MAX_ROWS + 1,
			)
		]
		_capped("Scheduled Operation", scheduled)
	return mapping.schedule_from_site(
		{
			"name": doc.name,
			"title": doc.title,
			"schedule_start": doc.schedule_start,
			"published_on": doc.published_on,
		},
		jobs,
		scheduled,
		_zone(),
	)


@frappe.whitelist(methods=["POST"])
def import_b2mml(content: str, apply: int | str = 0, line: str | None = None) -> dict:
	"""Read a B2MML document. Without `apply` this only reports what the import would do.

	With `apply=1`: work-unit equipment creates or updates Machines (code = equipment ID); an
	operations schedule creates a Draft Production Schedule (for `line` when given) whose rows a
	person reviews and builds. Material, personnel and process segment objects go to the
	`foames_b2mml_import` hooks. Returns the counts, the machines created and updated, the schedule
	created, what the hooks reported and every warning."""
	frappe.only_for(IMPORT_ROLES)
	try:
		doc = b2mml.parse(content or "")
	except b2mml.B2MMLError as error:
		frappe.throw(_("B2MML document refused: {0}").format(str(error)))
	do_apply = bool(cint(apply))
	result: dict[str, Any] = {
		"applied": do_apply,
		"counts": doc.counts(),
		"warnings": [],
		"created": [],
		"updated": [],
	}

	machines, warnings = mapping.machines_from_equipment(doc)
	result["warnings"].extend(warnings)
	if machines:
		frappe.has_permission("Machine", "read", throw=True)
		# Existence is a site fact: a machine the caller cannot read still exists, and updating it
		# then fails on the caller's own write permission.
		existing = set(
			frappe.get_all(
				"Machine",
				filters={"name": ("in", [m["code"] for m in machines])},
				pluck="name",
				limit_page_length=0,
			)
		)
		for fields in machines:
			(result["updated"] if fields["code"] in existing else result["created"]).append(fields["code"])
		if do_apply:
			for fields in machines:
				_upsert_machine(fields, fields["code"] in existing)

	result["schedule"] = None
	if doc.schedules:
		known = set(frappe.get_all("Machine", pluck="name", limit_page_length=0))
		known.update(result["created"])
		rows, warnings = mapping.schedule_rows_from(doc, known, _zone())
		result["warnings"].extend(warnings)
		result["schedule_rows"] = len(rows)
		if do_apply and rows:
			result["schedule"], reused = _create_schedule(doc, rows, line, result["warnings"])
			if reused:
				result["warnings"].append(
					_(
						"Draft Production Schedule {0} already holds this operations schedule; delete it or publish it to import again"
					).format(result["schedule"])
				)

	result["hooks"] = []
	if (
		doc.material_classes
		or doc.material_definitions
		or doc.material_lots
		or doc.personnel_classes
		or doc.persons
		or doc.process_segments
	):
		for path in frappe.get_hooks("foames_b2mml_import") or []:
			result["hooks"].append(_run_hook(path, doc, do_apply))
		if not result["hooks"]:
			result["warnings"].append(
				_(
					"Material, personnel and process segment objects were read; no app is registered under foames_b2mml_import to take them"
				)
			)
	return result


def _upsert_machine(fields: dict, exists: bool) -> None:
	if exists:
		doc = frappe.get_doc("Machine", fields["code"])
		doc.check_permission("write")
	else:
		doc = frappe.new_doc("Machine")
	for fieldname, value in fields.items():
		if exists and fieldname == "code":
			continue
		# The line comes from the equipment hierarchy, so an empty line moves the machine to the top
		# level; other fields left empty in the document keep their current value.
		if value not in (None, "") or fieldname in AUTHORITATIVE_MACHINE_FIELDS:
			doc.set(fieldname, value)
	if exists:
		doc.save()
	else:
		doc.insert()


def _run_hook(path: str, doc: Isa95Document, do_apply: bool) -> dict:
	"""One import hook in its own savepoint: its answer, or its error with its writes undone."""
	savepoint = "foames_b2mml_hook"
	frappe.db.savepoint(savepoint)
	try:
		return {"hook": path, "result": frappe.get_attr(path)(doc, do_apply)}
	except frappe.PermissionError:
		raise
	except Exception as error:  # skipcq: PYL-W0703 — one adapter's failure is reported, not fatal
		frappe.db.rollback(save_point=savepoint)
		frappe.log_error(title=f"foames_b2mml_import hook {path}")
		return {"hook": path, "error": f"{error.__class__.__name__}: {error}"}


def _create_schedule(
	doc: Isa95Document, rows: list[dict], line: str | None, warnings: list[str]
) -> tuple[str, bool]:
	"""The Draft schedule for the document's first operations schedule, and whether it already
	existed. A Draft with the same title and line is reused, so a retried import adds no copy.
	The schedule starts at the earliest release, or now when that release has passed, and its
	horizon reaches the latest due date up to the scheduler's limit."""
	frappe.has_permission("Production Schedule", "create", throw=True)
	starts = [get_datetime(r["release_date"]) for r in rows if r.get("release_date")]
	ends = [get_datetime(r["due_date"]) for r in rows if r.get("due_date")]
	start = max(min(starts), now_datetime()) if starts else now_datetime()
	horizon = 7
	if ends:
		days = (max(ends) - start).days + 1
		horizon = max(1, min(MAX_HORIZON_DAYS, days))
		if days > MAX_HORIZON_DAYS:
			warnings.append(
				_(
					"Operations due after {0} fall outside the {1}-day horizon; Build leaves them unscheduled"
				).format(add_days(start, MAX_HORIZON_DAYS), MAX_HORIZON_DAYS)
			)
	source = doc.schedules[0]
	# A bare operations request has no schedule id; its request ids name the Draft instead.
	request_ids = ", ".join(r.id for r in source.requests if r.id)
	title = (source.description or source.id or request_ids or _("B2MML import"))[:140]
	drafts = frappe.get_list(
		"Production Schedule",
		filters={"title": title, "status": "Draft"},
		fields=["name", "line"],
		limit_page_length=MAX_ROWS,
	)
	for draft in drafts:
		if (draft.line or "") == (line or ""):
			return draft.name, True
	schedule = frappe.new_doc("Production Schedule")
	schedule.title = title
	schedule.line = line
	schedule.schedule_start = start
	schedule.horizon_days = horizon
	schedule.dispatch_rule = "EDD"
	for row in rows:
		schedule.append("jobs", {k: v for k, v in row.items() if v not in (None, "")})
	schedule.insert()
	return schedule.name, False
