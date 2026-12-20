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

"""One season of a crop plan on its plots: dated tasks carried out as work-instruction runs."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate

from foames.foames_agriculture.crops import schedule, season_end, season_status, task_status


class CropSeason(Document):
	def validate(self):
		plan = frappe.get_doc("Crop Plan", self.crop_plan)
		if plan.disabled and self.is_new():
			frappe.throw(_("Crop Plan {0} is disabled").format(plan.name))
		self.crop = plan.crop
		self.end_date = season_end(getdate(self.start_date), plan.period_days)
		self.title = (self.title or "").strip() or f"{plan.plan_name} {getdate(self.start_date).isoformat()}"
		self.lot_id = (self.lot_id or "").strip() or self.name
		self._set_plots()
		self._set_tasks(plan)
		self.sync_runs()

	def _set_plots(self):
		seen = set()
		total = 0.0
		for row in self.plots:
			if row.facility_zone in seen:
				frappe.throw(_("Plot {0} is listed twice").format(row.facility_zone))
			seen.add(row.facility_zone)
			zone = frappe.db.get_value(
				"Facility Zone", row.facility_zone, ["boundary_area_ha", "floor_area"], as_dict=True
			)
			if not zone:
				frappe.throw(_("Facility Zone {0} does not exist").format(row.facility_zone))
			row.area_ha = flt(zone.boundary_area_ha) or flt(zone.floor_area) / 10000.0
			if flt(row.planted_quantity) < 0:
				frappe.throw(_("Row {0}: the planted quantity cannot be negative").format(row.idx))
			total += row.area_ha
		self.total_area_ha = round(total, 4)

	def _started(self):
		return [row for row in self.tasks if row.work_instruction_run]

	def _set_tasks(self, plan):
		rows = schedule(getdate(self.start_date), [t.as_dict() for t in plan.tasks])
		if not self.tasks:
			self.set("tasks", rows)
			return
		if not self.is_new() and self.has_value_changed("crop_plan"):
			if self._started():
				frappe.throw(_("Tasks of this season have started, so its crop plan stays as it is"))
			self.set("tasks", rows)
			return
		if not self.is_new() and self.has_value_changed("start_date"):
			# Re-date the plan's tasks that have not started; started tasks keep their dates.
			for row, new in zip(self.tasks, rows, strict=False):
				if row.task_name == new["task_name"] and not row.work_instruction_run:
					row.planned_start, row.planned_end = new["planned_start"], new["planned_end"]

	def sync_runs(self):
		"""Each task's status from its run, and the season's from its tasks."""
		names = [row.work_instruction_run for row in self._started()]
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
		for row in self.tasks:
			row.status = task_status(statuses.get(row.work_instruction_run))
		self.status = season_status(self.status, [row.status for row in self.tasks])
