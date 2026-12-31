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

"""A planned deviation (a concession or waiver), approved before the departure happens.

It is bounded by its scope, its dates and, when Limit by Quantity is set, a quantity. Submitting it
is the approval, which FoaMES Quality gives and the requester may not. Uses are recorded with
`record_use`, which refuses a use outside the bounds: that use needs a deviation instead.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, getdate, now_datetime, nowdate

from foames.foames_validation import deviations as dv


class Concession(Document):
	def before_insert(self):
		self.requested_by = self.requested_by or frappe.session.user

	def validate(self):
		self.quantity_used = flt(self.quantity_used)
		self.refresh_status()

	def before_submit(self):
		problems = dv.concession_problems(self.as_rule_dict())
		if problems:
			frappe.throw(
				_("The concession cannot be approved yet:") + "<br>" + "<br>".join(problems),
				title=_("Open items"),
			)
		if frappe.session.user == (self.requested_by or self.owner):
			frappe.throw(_("The person who requested a concession cannot also approve it"))
		self.approved_by = frappe.session.user
		self.approved_on = now_datetime()

	def on_submit(self):
		self.refresh_status(save=True)

	def on_cancel(self):
		self.db_set("status", dv.WITHDRAWN)

	def as_rule_dict(self) -> dict:
		return {
			"name": self.name,
			"title": self.title,
			"approved": self.docstatus == 1,
			"withdrawn": cint(self.withdrawn),
			"in_use": cint(self.in_use),
			"scope": self.scope,
			"requirement": self.requirement,
			"justification": self.justification,
			"valid_from": self.valid_from,
			"valid_until": self.valid_until,
			"limit_quantity": cint(self.limit_quantity),
			"quantity_limit": self.quantity_limit,
			"quantity_used": self.quantity_used,
		}

	def refresh_status(self, save=False):
		status = dv.concession_status(
			{**self.as_rule_dict(), "approved": self.docstatus == 1 or (save and self.docstatus != 2)},
			getdate(nowdate()),
		)
		if save:
			self.db_set("status", status)
		else:
			self.status = status


@frappe.whitelist(methods=["POST"])
def record_use(concession: str, quantity: float, note: str | None = None) -> dict:
	"""Record `quantity` used under an approved concession. Refused when the concession is not
	Active or the quantity would exceed its limit; the caller raises a deviation for that use."""
	doc = frappe.get_doc("Concession", concession)
	doc.check_permission("read")
	frappe.has_permission("Deviation", "create", throw=True)
	problem = dv.use_problem(doc.as_rule_dict(), flt(quantity), getdate(nowdate()))
	if problem:
		frappe.throw(_(problem), title=_("Not covered by the concession"))
	used = flt(doc.quantity_used) + flt(quantity)
	doc.db_set("quantity_used", used)
	if note:
		doc.add_comment("Info", _("Used {0} {1}: {2}").format(flt(quantity), doc.uom or "", note))
	doc.reload()
	doc.refresh_status(save=True)
	return {"quantity_used": used, "status": doc.status}


@frappe.whitelist(methods=["POST"])
def withdraw(concession: str) -> str:
	"""End an approved concession early."""
	doc = frappe.get_doc("Concession", concession)
	if not frappe.has_permission("Concession", "submit", doc=doc):
		frappe.throw(_("Only someone who may approve concessions can withdraw one"), frappe.PermissionError)
	if doc.docstatus != 1:
		frappe.throw(_("Only an approved concession can be withdrawn"))
	doc.db_set({"withdrawn": 1, "in_use": 0, "withdrawn_by": frappe.session.user, "status": dv.WITHDRAWN})
	return dv.WITHDRAWN


def refresh_statuses() -> int:
	"""Move approved concessions between Scheduled, Active, Expired and Exhausted as the dates pass."""
	changed = 0
	for name in frappe.get_all("Concession", filters={"docstatus": 1, "withdrawn": 0}, pluck="name"):
		doc = frappe.get_doc("Concession", name)
		status = dv.concession_status(doc.as_rule_dict(), getdate(nowdate()))
		if status != doc.status:
			doc.db_set("status", status)
			changed += 1
	return changed
