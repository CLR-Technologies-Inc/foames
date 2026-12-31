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
from frappe.utils import add_days, flt, getdate

from foames.foames_agriculture.crops import schedule, season_end, season_status
from foames.foames_agriculture.locks import FarmLockedDocument, hold_farm_lock
from foames.foames_agriculture.task_rows import keep_started_tasks, sync_task_statuses


class CropSeason(FarmLockedDocument, Document):
	def validate(self):
		plan = frappe.get_doc("Crop Plan", self.crop_plan)
		if plan.disabled and self.is_new():
			frappe.throw(_("Crop Plan {0} is disabled").format(plan.name))
		self.crop = plan.crop
		self.set("crop_use", plan.crop_use or "Harvest")
		self._set_end_date(plan)
		self.title = (self.title or "").strip() or f"{plan.plan_name} {getdate(self.start_date).isoformat()}"
		self._set_lot()
		self._set_plots()
		self._set_tasks(plan)
		self._keep_started_tasks()
		self.sync_runs()

	def _moved_by(self):
		"""Days the start date moved since the last save; 0 for a new season or an unmoved one."""
		before = self.get_doc_before_save()
		if self.is_new() or not before or not before.start_date:
			return 0
		return (getdate(self.start_date) - getdate(before.start_date)).days

	def _set_end_date(self, plan):
		"""A new season, or one given another plan, takes the plan's length. After that the season
		keeps its own length: a later edit to the plan leaves it as is, and a new start date moves
		the end by the same number of days."""
		if self.is_new() or self.has_value_changed("crop_plan") or not self.end_date:
			self.end_date = season_end(getdate(self.start_date), plan.period_days)
		elif self._moved_by():
			self.end_date = add_days(getdate(self.end_date), self._moved_by())

	def _set_lot(self):
		self.lot_id = (self.lot_id or "").strip() or self.name
		# Seasons and groups check lots in turn on one lock row, then read current rows with locking
		# reads, so one lot never names both a season and a group.
		hold_farm_lock()
		other = frappe.db.get_value(
			"Crop Season", {"lot_id": self.lot_id, "name": ["!=", self.name]}, "name", for_update=True
		)
		if other:
			frappe.throw(_("Lot {0} already belongs to Crop Season {1}").format(self.lot_id, other))
		group = frappe.db.get_value("Livestock Group", {"lot_id": self.lot_id}, "name", for_update=True)
		if group:
			frappe.throw(_("Lot {0} already belongs to Livestock Group {1}").format(self.lot_id, group))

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
		days = self._moved_by()
		if days:
			# Move the tasks that have not started by the same days; started tasks keep their dates.
			for row in self.tasks:
				if row.work_instruction_run:
					continue
				if row.planned_start:
					row.planned_start = add_days(getdate(row.planned_start), days)
				if row.planned_end:
					row.planned_end = add_days(getdate(row.planned_end), days)

	def _keep_started_tasks(self):
		keep_started_tasks(self)

	def sync_runs(self):
		"""Each task's status from its run, and the season's from its tasks."""
		self.set("status", season_status(self.status, sync_task_statuses(self)))
