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

"""A crop's season template: its length, spacing, produce and the dated tasks every season follows."""

import frappe
from frappe import _
from frappe.model.document import Document

from foames.foames_agriculture.crops import plan_errors


class CropPlan(Document):
	def validate(self):
		self.plan_name = (self.plan_name or "").strip()
		self.crop = (self.crop or "").strip()
		for field in ("row_spacing_m", "plant_spacing_m", "raw_manure_interval_days"):
			if (self.get(field) or 0) < 0:
				frappe.throw(_("{0} cannot be negative").format(_(self.meta.get_label(field))))
		errors = plan_errors([row.as_dict() for row in self.tasks], self.period_days)
		if errors:
			frappe.throw("<br>".join(errors), title=_("Check the plan's tasks"))
