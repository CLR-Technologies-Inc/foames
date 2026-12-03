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

"""A corrective or preventive action. It is closed only once someone other than its owner has
checked that it worked; a check that finds it Not Effective sends it back to In Progress."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import nowdate

from foames.foames_validation import deviations as dv


class CAPA(Document):
	def validate(self):
		rules = self.as_rule_dict()
		problems = dv.capa_problems(rules)
		if problems and self.status != dv.CAPA_CANCELLED:
			frappe.throw("<br>".join(_(p) for p in problems), title=_("CAPA incomplete"))
		if self.implemented_on and not self.effectiveness_due:
			self.effectiveness_due = dv.effectiveness_due(self.implemented_on)
		before = self.get_doc_before_save()
		if before and before.status in (dv.CAPA_CLOSED, dv.CAPA_CANCELLED) and self.status != before.status:
			frappe.throw(_("A closed or cancelled CAPA cannot be reopened; open a new one"))
		self.status = dv.capa_status(rules)
		if self.status == dv.CAPA_CLOSED and not self.closed_on:
			self.closed_on = nowdate()

	def as_rule_dict(self) -> dict:
		return {
			"name": self.name,
			"title": self.title,
			"status": self.status,
			"owner": self.owner_user,
			"due_on": self.due_on,
			"action_plan": self.action_plan,
			"action_taken": self.action_taken,
			"implemented_on": self.implemented_on,
			"effectiveness_due": self.effectiveness_due,
			"effectiveness_result": self.effectiveness_result,
			"effectiveness_evidence": self.effectiveness_evidence,
			"effectiveness_checked_by": self.effectiveness_checked_by,
		}
