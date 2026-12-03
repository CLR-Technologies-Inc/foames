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

"""A planned monitoring window after qualification.

Its sample target comes from a published basis (`foames.foames_validation.monitoring`). Samples are
entered by hand, or counted from a machine measurement's readings in the window. Submitting the
period is its review: it needs a final status (Target Met, Failed or Ended Short) and a reviewer who
is not its owner, and records the outcome.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, flt, getdate, now_datetime, nowdate

from foames.foames_validation import monitoring as mon

FINAL = (mon.TARGET_MET, mon.FAILED, mon.ENDED_SHORT)


class MonitoringPeriod(Document):
	def validate(self):
		if getdate(self.end_date) < getdate(self.start_date):
			frappe.throw(_("The end is before the start"))
		if self.source == "Machine Data" and not (self.machine and (self.measurement or "").strip()):
			frappe.throw(_("Name the Machine and the Measurement to count samples from machine data"))
		try:
			self.sample_target = mon.sample_target(self.plan())
		except ValueError as e:
			frappe.throw(str(e))
		self.refresh()

	def plan(self) -> dict:
		lower, upper = self.limit_values()
		return {
			"basis": self.basis,
			"fixed_count": self.fixed_count,
			"lot_size": self.lot_size,
			"inspection_level": self.inspection_level,
			"reliability": self.reliability,
			"confidence": self.confidence,
			"acceptance_number": self.acceptance_number,
			"start": self.start_date,
			"end": self.end_date,
			"lower_limit": lower,
			"upper_limit": upper,
			"min_ppk": flt(self.min_ppk) or None,
		}

	def limit_values(self):
		if self.source != "Machine Data":
			return None, None
		limits = self.limits or "Lower and Upper"
		lower = None if limits == "Upper Only" else flt(self.lower_limit)
		upper = None if limits == "Lower Only" else flt(self.upper_limit)
		return lower, upper

	def counts(self) -> tuple[int, int, list | None]:
		if self.source != "Machine Data":
			sampled = sum(cint(r.quantity) for r in self.samples)
			failures = sum(cint(r.failures) for r in self.samples)
			return sampled, failures, None
		from foames.foames_mes.spc_monitor import measurement_series

		readings = measurement_series(
			self.machine, self.measurement.strip(), self.start_date, add_days(getdate(self.end_date), 1)
		)
		values = [v for _t, v in readings]
		lower, upper = self.limit_values()
		failures = sum(
			1 for v in values if (lower is not None and v < lower) or (upper is not None and v > upper)
		)
		return len(values), failures, values

	def refresh(self):
		if self.docstatus == 1:
			return
		sampled, failures, values = self.counts()
		result = mon.evaluate(self.plan(), sampled, failures, getdate(nowdate()), values)
		self.status = result["status"]
		self.sampled_count = sampled
		self.failure_count = failures
		self.progress = round(100 * result["progress"], 1) if result["progress"] is not None else None
		cap = result["capability"]
		self.capability_summary = (
			_("Ppk {0}, Pp {1}, mean {2}, {3} out of specification, {4} readings").format(
				*(round(cap[k], 3) if cap.get(k) is not None else "n/a" for k in ("ppk", "pp", "mean")),
				cap.get("out_of_spec"),
				cap.get("n"),
			)
			if cap
			else None
		)
		self.open_items = "\n".join(result["problems"]) or None
		self.evaluated_on = now_datetime()

	def before_submit(self):
		self.refresh()
		if self.status not in FINAL:
			frappe.throw(
				_("The period is {0}; it can be reviewed once it has met its target, failed or ended").format(
					self.status
				)
			)
		if frappe.session.user == (self.owner_user or self.owner):
			frappe.throw(_("The owner of a monitoring period cannot also review it"))
		if not (self.conclusion or "").strip():
			frappe.throw(_("Write the conclusion before closing the period"))
		self.reviewed_by = frappe.session.user
		self.outcome = self.status


def refresh_open_periods() -> list[dict]:
	"""Re-evaluate every open period and return them for the findings."""
	out = []
	for name in frappe.get_all("Monitoring Period", filters={"docstatus": 0}, pluck="name"):
		doc = frappe.get_doc("Monitoring Period", name)
		before = (doc.status, doc.sampled_count, doc.failure_count)
		doc.refresh()
		if (doc.status, doc.sampled_count, doc.failure_count) != before:
			doc.db_set(
				{
					"status": doc.status,
					"sampled_count": doc.sampled_count,
					"failure_count": doc.failure_count,
					"progress": doc.progress,
					"capability_summary": doc.capability_summary,
					"open_items": doc.open_items,
					"evaluated_on": doc.evaluated_on,
				},
				update_modified=False,
			)
		out.append(
			{
				"name": doc.name,
				"title": doc.title,
				"status": doc.status,
				"target": doc.sample_target,
				"sampled": doc.sampled_count,
				"failures": doc.failure_count,
				"end": doc.end_date,
			}
		)
	return out
