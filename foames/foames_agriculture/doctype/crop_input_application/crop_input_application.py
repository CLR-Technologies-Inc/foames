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

"""One crop protection or fertilizer application on a season's plot, with the time people may enter the
plot again and the first day of harvest."""

import frappe
from frappe import _
from frappe.model.document import Document

from foames.foames_agriculture import safety
from foames.foames_agriculture.locks import hold_farm_lock


class CropInputApplication(Document):
	"""A product applied to a crop season's plot, with its re-entry time and harvest date."""

	def validate(self):
		"""Checks the application and fills its plot, re-entry time and harvest date."""
		season = frappe.get_doc("Crop Season", self.crop_season)
		season.check_permission("read")
		plots = [row.facility_zone for row in season.plots]
		if not self.facility_zone and len(plots) == 1:
			self.set("facility_zone", plots[0])
		self.set("product_name", (self.product_name or "").strip())
		errors = safety.application_errors(self.as_dict(), plots)
		if errors:
			frappe.throw("<br>".join(errors), title=_("Check the application"))
		self.set("reentry_from", safety.reentry_from(self.applied_at, self.reentry_interval_hours))
		self.set("harvest_from", safety.after_days(self.applied_at, self.preharvest_interval_days))

	def on_update(self):
		"""Moves the season's harvest hold to the latest harvest date of its applications."""
		refresh_harvest_hold(self.crop_season)
		before = self.get_doc_before_save()
		if before and before.crop_season != self.crop_season:
			refresh_harvest_hold(before.crop_season)

	def on_trash(self):
		"""Takes the application's harvest date out of the season's hold."""
		refresh_harvest_hold(self.crop_season, leaving=self.name)


def refresh_harvest_hold(season, leaving=None):
	"""Sets a season's Harvest Hold Until to the latest Harvest From date of its applications."""
	if not season or not frappe.db.exists("Crop Season", season):
		return
	# Lock the season so two applications saved together leave the later date.
	# The farm lock first, as every season and group save takes it.
	hold_farm_lock()
	frappe.db.get_value("Crop Season", season, "name", for_update=True)
	filters = {"crop_season": season}
	if leaving:
		filters["name"] = ["!=", leaving]
	dates = frappe.get_all("Crop Input Application", filters=filters, pluck="harvest_from")
	frappe.db.set_value(
		"Crop Season", season, "harvest_hold_until", safety.latest(dates), update_modified=False
	)
