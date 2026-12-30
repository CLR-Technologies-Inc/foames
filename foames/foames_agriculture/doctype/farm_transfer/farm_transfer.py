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
	"""Feed from a crop season, plot or item to a livestock group, or manure back to the land."""

	def validate(self):
		"""Checks the transfer and fills its lots, kilograms and raw manure warning."""
		season = self._season()
		self._normalize(season)
		errors = cycle.transfer_errors(
			self.as_dict(), [row.facility_zone for row in season.plots] if season else []
		)
		if errors:
			frappe.throw("<br>".join(errors), title=_("Check the transfer"))
		self._set_lots(season)
		self._set_kilograms()
		if season and self.transfer_type == cycle.MANURE:
			self._warn_raw_manure(season)

	def _season(self):
		"""The transfer's crop season, read with the user's permission, or None."""
		if not self.crop_season:
			return None
		season = frappe.get_doc("Crop Season", self.crop_season)
		season.check_permission("read")
		return season

	def _normalize(self, season):
		"""The unit defaults to kg, only manure is composted, and a one-plot season names its plot."""
		self.set("uom", (self.uom or "").strip() or "kg")
		if self.transfer_type != cycle.MANURE:
			self.set("composted", 0)
		if season and not self.facility_zone and len(season.plots) == 1:
			self.set("facility_zone", season.plots[0].facility_zone)

	def _set_lots(self, season):
		"""Sets the source and destination lots from the season and the group."""
		group_lot = None
		if self.livestock_group:
			frappe.has_permission("Livestock Group", "read", doc=self.livestock_group, throw=True)
			group_lot = frappe.db.get_value("Livestock Group", self.livestock_group, "lot_id")
		source, destination = cycle.lots(
			self.as_dict(), season.lot_id if season else None, group_lot or self.livestock_group
		)
		self.set("source_lot", source)
		self.set("destination_lot", destination)

	def _set_kilograms(self):
		"""Converts the quantity to kilograms, refusing a unit with no mass conversion."""
		kg = cycle.to_kg(self.quantity, self.uom)
		self.set("quantity_kg", kg or 0)
		if kg is None:
			frappe.msgprint(
				_("{0} has no kilogram conversion, so this transfer stays out of the kilogram totals").format(
					self.uom
				),
				indicator="orange",
				alert=True,
			)

	def _warn_raw_manure(self, season):
		"""Warns when raw manure goes on inside the plan's interval before harvest."""
		interval = frappe.db.get_value("Crop Plan", season.crop_plan, "raw_manure_interval_days")
		message = cycle.raw_manure_warning(self.transfer_date, self.composted, season.end_date, interval)
		if message:
			frappe.msgprint(message, title=_("Raw manure close to harvest"), indicator="orange")
