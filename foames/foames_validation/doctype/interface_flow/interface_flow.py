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

"""One flow of data into or out of FoaMES, with its OQ test and the record of each check."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, getdate, nowdate

from foames.foames_validation import system_oq as so


class InterfaceFlow(Document):
	def validate(self):
		problems = so.flow_problems(self.as_dict())
		if problems:
			frappe.throw("<br>".join(_(p) for p in problems), title=_("Interface flow incomplete"))
		for row in self.checks:
			row.checked_by = row.checked_by or frappe.session.user
		latest = max(self.checks, key=lambda r: (str(r.checked_on), r.idx), default=None)
		self.last_verified_on = latest.checked_on if latest else None
		self.last_result = latest.result if latest else None
		self.status = so.flow_status(
			{
				"retired": cint(self.retired),
				"last_result": self.last_result,
				"last_verified_on": self.last_verified_on,
				"reverify_days": self.reverify_days,
				"changed_on": self.changed_on,
			},
			getdate(nowdate()),
		)


@frappe.whitelist(methods=["POST"])
def record_check(flow: str, result: str, notes: str | None = None, evidence: str | None = None) -> str:
	"""Record one check of an interface flow today and return its new status."""
	doc = frappe.get_doc("Interface Flow", flow)
	doc.check_permission("write")
	if result not in ("Pass", "Fail"):
		frappe.throw(_("The result is Pass or Fail"))
	doc.append(
		"checks",
		{"checked_on": nowdate(), "result": result, "notes": notes, "evidence": evidence},
	)
	doc.save()
	return doc.status
