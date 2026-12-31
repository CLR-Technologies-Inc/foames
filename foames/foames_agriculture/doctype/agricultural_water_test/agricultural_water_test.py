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

"""One test of an agricultural water source for generic E. coli, with its result for the water's use."""

import frappe
from frappe import _
from frappe.model.document import Document

from foames.foames_agriculture import safety

WATER_SOURCE = "Water Source"


class AgriculturalWaterTest(Document):
	"""A generic E. coli test of a water source, marked Do Not Use where harvest water fails."""

	def validate(self):
		"""Checks the test and fills its result."""
		zone_type = frappe.db.get_value("Facility Zone", self.water_source, "zone_type")
		if zone_type != WATER_SOURCE:
			frappe.throw(_("Facility Zone {0} is not a Water Source").format(self.water_source))
		errors = safety.water_errors(self.as_dict())
		if errors:
			frappe.throw("<br>".join(errors), title=_("Check the water test"))
		self.set("result", safety.water_result(self.water_use, self.e_coli_per_100ml, self.result_date))
		if self.result == safety.DO_NOT_USE:
			frappe.msgprint(
				_("Generic E. coli was detected, so this water is not for harvest or post-harvest use"),
				title=_("Do not use this water"),
				indicator="red",
			)
