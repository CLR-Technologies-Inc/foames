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

"""A measuring instrument in the calibration register. Its status follows its last calibration and
its due date; the rules are in `foames.foames_mes.calibration`."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, getdate, nowdate

from foames.foames_mes import calibration as cal


class MeasuringInstrument(Document):
	def validate(self):
		if cint(self.calibration_interval_days) < 0:
			frappe.throw(_("The calibration interval cannot be negative"))
		if self.range_low is not None and self.range_high is not None and self.range_high < self.range_low:
			frappe.throw(_("Range High is below Range Low"))
		if self.last_calibrated_on:
			self.next_due_on = cal.next_due(self.last_calibrated_on, self.calibration_interval_days)
		self.status = cal.instrument_status(self.as_rule_dict(), getdate(nowdate()))

	def as_rule_dict(self) -> dict:
		return {
			"name": self.name,
			"title": self.title,
			"critical": cint(self.critical),
			"machine": self.machine,
			"out_of_service": cint(self.out_of_service),
			"last_result": self.last_result,
			"last_calibrated_on": self.last_calibrated_on,
			"next_due_on": self.next_due_on,
		}


def refresh_statuses(today=None) -> int:
	"""Move instruments between Calibrated, Due Soon and Overdue as the dates pass."""
	today = getdate(today or nowdate())
	changed = 0
	for doc in frappe.get_all(
		"Measuring Instrument",
		fields=["name", "status", "out_of_service", "last_result", "last_calibrated_on", "next_due_on"],
	):
		status = cal.instrument_status(doc, today)
		if status != doc.status:
			frappe.db.set_value("Measuring Instrument", doc.name, "status", status, update_modified=False)
			changed += 1
	return changed
