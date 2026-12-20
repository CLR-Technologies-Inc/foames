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

"""Crop seasons on a site: starting a season task as a work-instruction run, following runs, finding
the plot that holds a point, and the daily check."""

import frappe
from frappe import _
from frappe.utils import nowdate

from foames.foames_agriculture import geo
from foames.foames_agriculture.crops import (
	IN_PROGRESS,
	OPEN_SEASONS,
	STOPPED,
	findings,
	season_status,
	task_status,
)

AGENT = "foames-agriculture"


@frappe.whitelist(methods=["POST"])
def start_task(season: str, task: str | int, machine: str | None = None) -> dict:
	"""Start a season task's work instruction as a run, at a machine when given, and link the run.

	``task`` is the task row's name or its row number. Needs read on the season and create on Work
	Instruction Run. The run uses the Released revision of the task's instruction code, so a season
	planned on an earlier revision runs the revision in use today. A Stopped task (its run was
	aborted) starts again with a new run."""
	from foames.foames_mes.doctype.work_instruction_run.work_instruction_run import start_run

	# Lock the season so two starts of one task create one run.
	frappe.db.get_value("Crop Season", season, "name", for_update=True)
	doc = frappe.get_doc("Crop Season", season)
	doc.check_permission("read")
	if doc.status not in OPEN_SEASONS:
		frappe.throw(_("Crop Season {0} is {1}").format(doc.name, _(doc.status)))
	row = next((r for r in doc.tasks if r.name == task or str(r.idx) == str(task)), None)
	if not row:
		frappe.throw(_("Crop Season {0} has no task {1}").format(doc.name, task))
	current_run = frappe.db.get_value("Crop Season Task", row.name, "work_instruction_run", for_update=True)
	if current_run and row.status != STOPPED:
		frappe.throw(_("{0} already has run {1}").format(row.task_name, current_run))
	if not row.work_instruction:
		frappe.throw(_("{0} has no work instruction to run").format(row.task_name))
	instruction = released_revision(row.work_instruction)
	run = start_run(instruction, machine=machine)
	row.work_instruction = instruction
	row.work_instruction_run = run["name"]
	row.status = IN_PROGRESS
	doc.status = season_status(doc.status, [r.status for r in doc.tasks])
	# The run is the permission-checked act; linking it back is bookkeeping.
	doc.flags.ignore_permissions = True
	doc.flags.restarting_task = row.name
	doc.save()
	return {"season": doc.name, "status": doc.status, "task": row.idx, "run": run}


def released_revision(work_instruction: str) -> str:
	"""The Released revision of a work instruction's code: the instruction itself when it is Released,
	else the newest Released revision with the same code."""
	wi = frappe.db.get_value(
		"Work Instruction", work_instruction, ["name", "instruction_code", "status"], as_dict=True
	)
	if not wi:
		frappe.throw(_("Work Instruction {0} does not exist").format(work_instruction))
	if wi.status == "Released":
		return wi.name
	current = frappe.get_all(
		"Work Instruction",
		filters={"instruction_code": wi.instruction_code, "status": "Released"},
		order_by="revision desc",
		limit_page_length=1,
		pluck="name",
	)
	if not current:
		frappe.throw(
			_("Work Instruction {0} has no Released revision to run").format(wi.instruction_code or wi.name)
		)
	return current[0]


def on_run_update(doc, method=None):  # skipcq: PYL-W0613 — doc_events handler signature
	"""Work Instruction Run hook: set the season tasks this run carries out to the run's status.

	The season and its tasks are read with locking reads, which return the latest committed values,
	so runs that change together update a season one after the other. Only the status of this run's
	tasks and the season's status are written; every other field stays as the season holds it."""
	parents = frappe.get_all(
		"Crop Season Task",
		filters={"parenttype": "Crop Season", "work_instruction_run": doc.name},
		pluck="parent",
	)
	status = task_status(doc.status)
	for name in sorted(set(parents)):
		_apply_run(name, doc.name, status)


def _apply_run(season, run, status):
	current = frappe.db.get_value("Crop Season", season, "status", for_update=True)
	rows = frappe.db.get_values(
		"Crop Season Task",
		{"parenttype": "Crop Season", "parent": season},
		["name", "status", "work_instruction_run"],
		as_dict=True,
		for_update=True,
	)
	changed = [row.name for row in rows if row.work_instruction_run == run and row.status != status]
	statuses = [status if row.work_instruction_run == run else row.status for row in rows]
	new_status = season_status(current, statuses)
	for row in changed:
		frappe.db.set_value("Crop Season Task", row, "status", status, update_modified=False)
	if changed or new_status != current:
		frappe.db.set_value("Crop Season", season, "status", new_status)


def _coordinate(value, label: str, limit: float) -> float:
	try:
		number = float(value)
	except (TypeError, ValueError):
		frappe.throw(_("{0} must be a number").format(label))
	if not -limit <= number <= limit:
		frappe.throw(_("{0} must be between -{1} and {1}").format(label, limit))
	return round(number, 9)


@frappe.whitelist()
def locate_plot(longitude: float, latitude: float) -> dict:
	"""The Facility Zones whose boundary holds a point, the most specific (smallest) first."""
	lon = _coordinate(longitude, _("Longitude"), 180)
	lat = _coordinate(latitude, _("Latitude"), 90)
	zones = frappe.get_list(
		"Facility Zone",
		filters={"disabled": 0, "boundary": ["is", "set"]},
		fields=["name", "boundary"],
		limit_page_length=0,
	)
	return {"longitude": lon, "latitude": lat, "zones": geo.locate(zones, lon, lat)}


def open_seasons():
	"""Open seasons with their tasks, as the pure findings read them."""
	seasons = frappe.get_all(
		"Crop Season",
		filters={"status": ["in", list(OPEN_SEASONS)]},
		fields=["name", "title", "status", "end_date"],
	)
	for season in seasons:
		season["tasks"] = frappe.get_all(
			"Crop Season Task",
			filters={"parenttype": "Crop Season", "parent": season["name"]},
			fields=["name", "idx", "task_name", "planned_start", "planned_end", "status"],
			order_by="idx asc",
		)
	return seasons


def check_crop_seasons():
	"""Daily: suggestions for overdue season tasks, seasons due to start and seasons ready to close."""
	from foames.foames_mes.doctype.agent_suggestion.agent_suggestion import raise_suggestions

	return raise_suggestions(findings(open_seasons(), nowdate()), agent=AGENT)
