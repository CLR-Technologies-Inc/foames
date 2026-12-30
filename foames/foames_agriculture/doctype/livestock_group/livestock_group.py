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

"""A herd, flock or single animal: its animals, where it grazes and is housed, and its care tasks."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, nowdate

from foames.foames_agriculture import livestock
from foames.foames_agriculture.locks import FarmLockedDocument, hold_farm_lock
from foames.foames_agriculture.task_rows import keep_started_tasks, sync_task_statuses


class LivestockGroup(FarmLockedDocument, Document):
	"""A herd or flock kept and fed as one unit, with its animals, placements and care tasks."""

	def validate(self):
		"""Checks the group and fills its head count, livestock units, lot and placements."""
		self.set("group_name", (self.group_name or "").strip())
		self._set_lot()
		self._check_animals()
		self.set("head_count", livestock.head_count([a.as_dict() for a in self.animals], self.head_count))
		if flt(self.tlu_per_head) < 0:
			frappe.throw(_("TLU per Head cannot be negative"))
		before = self.get_doc_before_save()
		if before and before.species != self.species:
			# A factor that came from the old species follows the new one; a factor people set, or
			# enter with the new species, stays.
			unchanged = flt(self.tlu_per_head) == flt(before.tlu_per_head)
			if unchanged and flt(self.tlu_per_head) == livestock.tlu_factor(before.species):
				self.set("tlu_per_head", 0)
		self.set("tlu_per_head", livestock.tlu_factor(self.species, self.tlu_per_head))
		self.set("total_tlu", round(self.head_count * self.tlu_per_head, 3))
		self._set_placements()
		keep_started_tasks(self)
		sync_task_statuses(self)

	def _set_lot(self):
		"""Sets the lot and keeps it unique across groups and crop seasons."""
		self.set("lot_id", (self.lot_id or "").strip() or self.group_name or self.name)
		# Lot and tag checks take turns on one lock row, then read current rows with locking reads.
		hold_farm_lock()
		other = frappe.db.get_value(
			"Livestock Group",
			{"lot_id": self.lot_id, "name": ["!=", self.name or ""]},
			"name",
			for_update=True,
		)
		if other:
			frappe.throw(_("Lot {0} already belongs to Livestock Group {1}").format(self.lot_id, other))
		season = frappe.db.get_value("Crop Season", {"lot_id": self.lot_id}, "name", for_update=True)
		if season:
			frappe.throw(_("Lot {0} already belongs to Crop Season {1}").format(self.lot_id, season))

	def _check_animals(self):
		"""Refuses an active tag that another group already holds."""
		for row in self.animals:
			row.tag_id = (row.tag_id or "").strip()
			row.national_id = (row.national_id or "").strip()
			row.id_scheme = (row.id_scheme or "").strip()
			row.status = row.status or livestock.ACTIVE
		errors = livestock.animal_errors([a.as_dict() for a in self.animals])
		if errors:
			frappe.throw("<br>".join(errors), title=_("Check the animals"))
		active = [a.tag_id for a in self.animals if a.status == livestock.ACTIVE]
		if not active:
			return
		# _set_lot already holds the farm lock, so a group saving one of these tags at the same moment
		# waits for this save; the locking read sees tags that committed before it.
		animal = frappe.qb.DocType("Livestock Animal")
		other = (
			frappe.qb.from_(animal)
			.select(animal.tag_id, animal.parent)
			.where(animal.parenttype == "Livestock Group")
			.where(animal.parent != (self.name or ""))
			.where(animal.tag_id.isin(active))
			.where(animal.status == livestock.ACTIVE)
			.for_update()
			.run(as_dict=True)
		)
		if other:
			frappe.throw(
				_("Animal {0} is active in Livestock Group {1}; mark it Moved Out there first").format(
					other[0].tag_id, other[0].parent
				)
			)

	def _set_placements(self):
		"""Checks placements and fills each one's area and stocking rate."""
		errors = livestock.placement_errors([p.as_dict() for p in self.placements])
		if errors:
			frappe.throw("<br>".join(errors), title=_("Check the placements"))
		for row in self.placements:
			zone = frappe.db.get_value(
				"Facility Zone", row.facility_zone, ["boundary_area_ha", "floor_area"], as_dict=True
			)
			if not zone:
				frappe.throw(_("Facility Zone {0} does not exist").format(row.facility_zone))
			row.area_ha = flt(zone.boundary_area_ha) or flt(zone.floor_area) / 10000.0
			head = row.head_count or self.head_count
			row.stocking_rate = livestock.stocking_rate(head * self.tlu_per_head, row.area_ha)
		current = livestock.current_placements(self.placements, nowdate())
		self.set("current_zone", current[0].facility_zone if current else None)
		self.set("current_stocking_rate", current[0].stocking_rate if current else 0)
