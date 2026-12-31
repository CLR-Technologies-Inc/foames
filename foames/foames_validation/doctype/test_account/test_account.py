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

"""A user account made for qualification testing. It must expire, and it is disabled before the
system goes into productive use; the daily check flags one left enabled."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, now_datetime


class TestAccount(Document):
	def validate(self):
		self.enabled = cint(frappe.db.get_value("User", self.user, "enabled"))


# A real action on the Test Account record (validation test users), not a test-only endpoint.
@frappe.whitelist(methods=["POST"])  # nosemgrep
def disable(test_account: str) -> None:
	"""Disable the test account's user and record who did it and when."""
	doc = frappe.get_doc("Test Account", test_account)
	doc.check_permission("write")
	if not frappe.has_permission("User", "write", doc=doc.user):
		frappe.throw(_("You may not change user {0}").format(doc.user), frappe.PermissionError)
	frappe.db.set_value("User", doc.user, "enabled", 0)
	doc.db_set({"enabled": 0, "disabled_on": now_datetime(), "disabled_by": frappe.session.user})
