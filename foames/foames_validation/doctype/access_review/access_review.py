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

"""A periodic review of every account's roles.

**Load Accounts** fills one row per account with its roles, last login and flags (dormant, never
logged in, privileged, possibly shared, no roles, a registered test account, disabled with an API
key). Submitting completes the review: every flagged account needs a decision, keeping a flagged
account needs a reason, and the reviewer may not decide on their own account. FoaMES does not
change any account: people carry out the decisions.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, getdate

from foames.foames_validation import system_oq as so


class AccessReview(Document):
	def before_insert(self):
		self.reviewer = frappe.session.user

	def validate(self):
		self.reviewer = self.reviewer or frappe.session.user
		# the row field is account_flags: `flags` is reserved on every Frappe document
		self.flagged = sum(1 for e in self.entries if (e.account_flags or "").strip())
		problems = so.review_problems(
			[{**e.as_dict(), "flags": e.account_flags} for e in self.entries], self.reviewer
		)
		self.open_items = "\n".join(problems) if problems else None

	def before_submit(self):
		if not self.entries:
			frappe.throw(_("Load the accounts before completing the review"))
		if frappe.session.user != self.reviewer:
			self.reviewer = frappe.session.user
			self.validate()
		if self.open_items:
			frappe.throw(
				_("The review cannot be completed yet:") + "<br>" + self.open_items.replace("\n", "<br>"),
				title=_("Open items"),
			)

	@frappe.whitelist(methods=["POST"])
	def load_accounts(self):
		"""Fill the accounts table from the site's users, keeping decisions already made."""
		from foames.foames_validation.system_oq_api import account_rows

		self.check_permission("write")
		decided = {e.user: (e.decision, e.reason) for e in self.entries}
		self.set("entries", [])
		for row in account_rows(
			getdate(self.review_date),
			foames_only=self.scope != "All System Users",
			reviewer=self.reviewer or frappe.session.user,
			dormant_days=cint(self.dormant_days) or so.DEFAULT_DORMANT_DAYS,
		):
			decision, reason = decided.get(row["user"], (None, None))
			flags = row.pop("flags", "")
			self.append("entries", {**row, "account_flags": flags, "decision": decision, "reason": reason})
		self.save()
