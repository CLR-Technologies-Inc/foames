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

"""One movement in the farm cycle: feed from a plot to livestock, or manure from livestock back onto a
plot, with the lots it runs between."""

import frappe
from frappe import _
from frappe.model.document import Document

from foames.foames_agriculture import cycle


class FarmTransfer(Document):
	def validate(self):
		self.uom = (self.uom or "").strip() or "kg"
		if self.transfer_type != cycle.MANURE:
			self.composted = 0
		season = self._season()
		plots = [row.facility_zone for row in season.plots] if season else []
		if season and not self.facility_zone and len(plots) == 1:
			self.facility_zone = plots[0]
		errors = cycle.transfer_errors(self.as_dict(), plots)
		if errors:
			frappe.throw("<br>".join(errors), title=_("Check the transfer"))
		group_lot = frappe.db.get_value("Livestock Group", self.livestock_group, "lot_id")
		self.source_lot, self.destination_lot = cycle.lots(
			self.as_dict(), season.lot_id if season else None, group_lot or self.livestock_group
		)
		kg = cycle.to_kg(self.quantity, self.uom)
		self.quantity_kg = kg or 0
		if kg is None:
			frappe.msgprint(
				_("{0} has no kilogram conversion, so this transfer stays out of the kilogram totals").format(
					self.uom
				),
				indicator="orange",
				alert=True,
			)
		if season and self.transfer_type == cycle.MANURE:
			self._warn_raw_manure(season)

	def _season(self):
		if not self.crop_season:
			return None
		season = frappe.get_doc("Crop Season", self.crop_season)
		season.check_permission("read")
		return season

	def _warn_raw_manure(self, season):
		interval = frappe.db.get_value("Crop Plan", season.crop_plan, "raw_manure_interval_days")
		message = cycle.raw_manure_warning(self.transfer_date, self.composted, season.end_date, interval)
		if message:
			frappe.msgprint(message, title=_("Raw manure close to harvest"), indicator="orange")
