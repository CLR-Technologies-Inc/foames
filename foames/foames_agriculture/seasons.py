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
from frappe.utils import flt, nowdate

from foames.foames_agriculture import geo
from foames.foames_agriculture.crops import IN_PROGRESS, OPEN_SEASONS, findings, season_status

AGENT = "foames-agriculture"


@frappe.whitelist(methods=["POST"])
def start_task(season: str, task: str | int, machine: str | None = None) -> dict:
	"""Start a season task's work instruction as a run, at a machine when given, and link the run.

	``task`` is the task row's name or its row number. Needs read on the season and create on Work
	Instruction Run; the instruction must be Released."""
	from foames.foames_mes.doctype.work_instruction_run.work_instruction_run import start_run

	doc = frappe.get_doc("Crop Season", season)
	doc.check_permission("read")
	if doc.status not in OPEN_SEASONS:
		frappe.throw(_("Crop Season {0} is {1}").format(doc.name, _(doc.status)))
	row = next((r for r in doc.tasks if r.name == task or str(r.idx) == str(task)), None)
	if not row:
		frappe.throw(_("Crop Season {0} has no task {1}").format(doc.name, task))
	if row.work_instruction_run:
		frappe.throw(_("{0} already has run {1}").format(row.task_name, row.work_instruction_run))
	if not row.work_instruction:
		frappe.throw(_("{0} has no work instruction to run").format(row.task_name))
	run = start_run(row.work_instruction, machine=machine)
	row.work_instruction_run = run["name"]
	row.status = IN_PROGRESS
	doc.status = season_status(doc.status, [r.status for r in doc.tasks])
	# The run is the permission-checked act; linking it back is bookkeeping.
	doc.flags.ignore_permissions = True
	doc.save()
	return {"season": doc.name, "status": doc.status, "task": row.idx, "run": run}


def on_run_update(doc, method=None):
	"""Work Instruction Run hook: refresh the seasons whose tasks it carries out."""
	parents = frappe.get_all(
		"Crop Season Task",
		filters={"parenttype": "Crop Season", "work_instruction_run": doc.name},
		pluck="parent",
	)
	for name in set(parents):
		season = frappe.get_doc("Crop Season", name)
		before = (season.status, [r.status for r in season.tasks])
		season.sync_runs()
		if (season.status, [r.status for r in season.tasks]) != before:
			season.flags.ignore_permissions = True
			season.save()


@frappe.whitelist()
def locate_plot(longitude: float, latitude: float) -> dict:
	"""The Facility Zones whose boundary holds a point, the most specific (smallest) first."""
	try:
		lon, lat = flt(longitude, 9), flt(latitude, 9)
		geo.contains({"type": "Point", "coordinates": [lon, lat]}, lon, lat)
	except geo.BoundaryError as exc:
		frappe.throw(str(exc))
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
			fields=["idx", "task_name", "planned_start", "planned_end", "status"],
			order_by="idx asc",
		)
	return seasons


def check_crop_seasons():
	"""Daily: suggestions for overdue season tasks, seasons due to start and seasons ready to close."""
	from foames.foames_mes.doctype.agent_suggestion.agent_suggestion import raise_suggestions

	return raise_suggestions(findings(open_seasons(), nowdate()), agent=AGENT)
