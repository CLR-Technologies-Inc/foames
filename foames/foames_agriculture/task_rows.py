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

"""Task rows shared by Crop Seasons and Livestock Groups (the Crop Season Task table): a started task
keeps its place and dates, and each task's status follows its work-instruction run."""

import frappe
from frappe import _

from foames.foames_agriculture.crops import DONE, STOPPED, task_status

# A started task keeps these as they were; a restarted Stopped task takes a new run and revision.
KEPT_WHEN_STARTED = ("task_name", "planned_start", "planned_end")
KEPT_WHILE_RUNNING = ("work_instruction", "work_instruction_run")


def keep_started_tasks(doc):
	"""A task with a run stays on ``doc`` with its name and dates, and its instruction and run stay
	linked. A Stopped task takes a new run only through starting it again, which names the row it
	restarts in ``doc.flags.restarting_task``."""
	before = doc.get_doc_before_save()
	if not before:
		return
	rows = {row.name: row for row in doc.tasks}
	for old in before.tasks:
		if not old.work_instruction_run:
			continue
		row = rows.get(old.name)
		if not row:
			frappe.throw(
				_("{0} has run {1}, so it stays on the {2}").format(
					old.task_name, old.work_instruction_run, _(doc.doctype)
				)
			)
		restarted = (
			old.status == STOPPED
			and doc.flags.restarting_task == old.name
			and row.work_instruction_run
			and row.work_instruction_run != old.work_instruction_run
		)
		kept = KEPT_WHEN_STARTED if restarted else KEPT_WHEN_STARTED + KEPT_WHILE_RUNNING
		for field in kept:
			if _plain(old.get(field)) != _plain(row.get(field)):
				frappe.throw(
					_("{0} has run {1}, so its {2} stays as it is").format(
						old.task_name,
						old.work_instruction_run,
						_(frappe.get_meta("Crop Season Task").get_label(field)),
					)
				)


def sync_task_statuses(doc):
	"""Each task's status from its run; returns the statuses in row order."""
	names = [row.work_instruction_run for row in doc.tasks if row.work_instruction_run]
	statuses = (
		dict(
			frappe.get_all(
				"Work Instruction Run",
				filters={"name": ["in", names]},
				fields=["name", "status"],
				as_list=True,
			)
		)
		if names
		else {}
	)
	stored = _stored_finishes(doc)
	for row in doc.tasks:
		status = task_status(statuses.get(row.work_instruction_run))
		# The run hook writes Done or Stopped onto the row after the parent's row lock, which this save
		# already holds. A finish stored for the same run is current, so it stays even when this
		# transaction's snapshot still reads the run as in progress.
		finished = stored.get(row.name)
		if finished and finished[0] == row.work_instruction_run and row.work_instruction_run:
			status = finished[1]
		row.status = status
	return [row.status for row in doc.tasks]


def _stored_finishes(doc):
	"""The rows of ``doc`` stored as Done or Stopped, as ``{row: (run, status)}``, read with a locking
	read so they show what the run hook last committed."""
	if doc.is_new():
		return {}
	rows = frappe.db.get_values(
		"Crop Season Task",
		{"parenttype": doc.doctype, "parent": doc.name},
		["name", "status", "work_instruction_run"],
		as_dict=True,
		for_update=True,
	)
	return {r.name: (r.work_instruction_run, r.status) for r in rows if r.status in (DONE, STOPPED)}


def _plain(value):
	"""A field value in one comparable form: dates as ISO text, empty as None."""
	if value in (None, ""):
		return None
	if hasattr(value, "isoformat"):
		return value.isoformat()[:10]
	return str(value)
