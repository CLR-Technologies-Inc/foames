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

"""A departure from an approved requirement, found after it happened.

Anyone on the floor can raise one. It is investigated, given an impact assessment and a disposition,
and closed by someone who neither raised nor investigated it. A Major or Critical deviation needs a
root cause and a CAPA (or a written reason why none is needed). The rules are in
`foames.foames_validation.deviations`.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, nowdate

from foames.foames_validation import deviations as dv


class Deviation(Document):
	def before_insert(self):
		self.raised_by = self.raised_by or frappe.session.user

	def validate(self):
		before = self.get_doc_before_save()
		old = before.status if before else None
		problem = dv.transition_problem(old, self.status)
		if problem:
			frappe.throw(_(problem[0].upper() + problem[1:]))
		due = dv.due_date(self.classification, self.discovered_on, self.due_on)
		self.due_on = due
		self.overdue = 1 if dv.is_overdue(self.as_rule_dict(), getdate(nowdate())) else 0
		if self.status == dv.CLOSED and old != dv.CLOSED:
			problems = dv.closure_problems(self.as_rule_dict(), frappe.session.user)
			if problems:
				frappe.throw(
					_("The deviation cannot be closed yet:") + "<br>" + "<br>".join(problems),
					title=_("Open items"),
				)
			self.closed_by = frappe.session.user
			self.closed_on = nowdate()
			self.open_items = None
		elif self.status not in dv.DEVIATION_FINAL:
			problems = dv.closure_problems(self.as_rule_dict(), approver=None)
			self.open_items = "\n".join(problems) if problems else None
		if self.status in dv.DEVIATION_FINAL:
			self.overdue = 0

	def as_rule_dict(self) -> dict:
		return {
			"name": self.name,
			"title": self.title,
			"classification": self.classification,
			"category": self.category,
			"status": self.status,
			"description": self.description,
			"impact_assessment": self.impact_assessment,
			"disposition": self.disposition,
			"conditions": self.conditions,
			"root_cause": self.root_cause,
			"capa": self.capa,
			"no_capa_reason": self.no_capa_reason,
			"raised_by": self.raised_by,
			"investigator": self.investigator,
			"discovered_on": self.discovered_on,
			"due_on": self.due_on,
			"machine": self.machine,
			"process_name": self.process_name,
			"source_doctype": self.source_doctype,
			"source_name": self.source_name,
		}


@frappe.whitelist(methods=["POST"])
def make_capa(deviation: str) -> str:
	"""Create a draft CAPA for a deviation, link it back and return its name."""
	doc = frappe.get_doc("Deviation", deviation)
	doc.check_permission("write")
	if doc.capa:
		return doc.capa
	capa = frappe.get_doc(
		{
			"doctype": "CAPA",
			"title": doc.title,
			"capa_type": "Corrective",
			"deviation": doc.name,
			"machine": doc.machine,
			"source_doctype": "Deviation",
			"source_name": doc.name,
			"problem": doc.description,
			"root_cause": doc.root_cause,
			"action_plan": _("To be written"),
			"owner_user": doc.investigator or frappe.session.user,
			"due_on": doc.due_on or nowdate(),
		}
	).insert()
	doc.db_set("capa", capa.name)
	return capa.name
