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

"""One calibration of a measuring instrument.

Each point is judged as found and as left against the tolerance (copied from the instrument when
the record leaves it empty). Submitting the record updates the instrument's last calibration, result
and next due date. When the instrument was out of tolerance as found, the record asks for an impact
assessment of what the instrument measured since its last good calibration, which can be written
after submission.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, now_datetime

from foames.foames_mes import calibration as cal


def _stored(value):
	return None if value is None else flt(value, 9)


class CalibrationRecord(Document):
	def validate(self):
		if self._action == "update_after_submit":
			# readings are frozen once submitted; judging them again only adds float noise
			return
		instrument = frappe.get_doc("Measuring Instrument", self.instrument)
		if self.tolerance in (None, "") or (not flt(self.tolerance) and instrument.tolerance):
			self.tolerance = instrument.tolerance
		self.tolerance_type = self.tolerance_type or instrument.tolerance_type or "Absolute"
		if instrument.range_high is not None and instrument.range_low is not None:
			self.span = flt(instrument.range_high) - flt(instrument.range_low)
		judged = []
		for row in self.points:
			try:
				out = cal.judge_point(
					{"nominal": row.nominal, "as_found": row.as_found, "as_left": row.as_left},
					self.tolerance,
					self.tolerance_type,
					self.span,
				)
			except ValueError as e:
				frappe.throw(_("Point {0}: {1}").format(row.idx, str(e)))
			# round to the column's 9 decimals so the stored and in-memory values agree
			row.allowed = _stored(out["allowed"])
			row.as_found_error = _stored(out["as_found_error"])
			row.as_left_error = _stored(out["as_left_error"])
			row.as_found_result = out["as_found_result"]
			row.as_left_result = out["as_left_result"]
			judged.append(out)
		self.result = cal.record_result(judged)

	def before_submit(self):
		if self.result == cal.INCOMPLETE:
			frappe.throw(_("Record the as-found reading of every point before submitting"))

	def on_submit(self):
		instrument = frappe.get_doc("Measuring Instrument", self.instrument)
		latest = instrument.last_calibrated_on and str(instrument.last_calibrated_on) > str(
			self.calibrated_on
		)
		if latest:
			return  # an older record entered late does not move the instrument back
		instrument.last_calibrated_on = self.calibrated_on
		instrument.last_result = self.result
		instrument.last_record = self.name
		instrument.save(ignore_permissions=True)

	def on_update_after_submit(self):
		if (self.impact_assessment or "").strip() and not self.impact_assessed_by:
			self.db_set({"impact_assessed_by": frappe.session.user, "impact_assessed_on": now_datetime()})

	def needs_impact_assessment(self) -> bool:
		return cal.as_found_failed(self.result) and not (self.impact_assessment or "").strip()
