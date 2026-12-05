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

"""Computerized-system OQ on a Frappe site: interface flow checks, access review, test accounts,
the role matrix, the security checks and the daily check."""

import frappe
from frappe.utils import add_days, nowdate

from foames.foames_validation import system_oq as so
from foames.foames_validation.doctype.interface_flow.interface_flow import record_check
from foames.foames_validation.doctype.test_account.test_account import disable
from foames.foames_validation.report.role_permission_matrix.role_permission_matrix import execute as matrix
from foames.foames_validation.report.system_security_checks.system_security_checks import execute as checks
from foames.foames_validation.system_oq_api import check_system_oq
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import as_user, make_user

REVIEWER = "oq-reviewer@example.com"
OTHER = "oq-reviewer-2@example.com"
TESTER = "oq-test-account@example.com"


def make_flow(flow_id="T-IF-01", **values):
	if frappe.db.exists("Interface Flow", flow_id):
		frappe.delete_doc("Interface Flow", flow_id, force=True)
	doc = {
		"doctype": "Interface Flow",
		"flow_id": flow_id,
		"title": "Filler counts to FoaMES",
		"source_system": "Filler PLC",
		"target_system": "FoaMES",
		"mechanism": "OPC UA",
		"data_carried": "Good and reject counts",
		"test_method": "Run 100 units and compare the counts",
	}
	doc.update(values)
	return frappe.get_doc(doc).insert()


class TestSystemOQ(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		make_user(REVIEWER, "FoaMES Quality")
		make_user(OTHER, "FoaMES Quality")
		make_user(TESTER, "FoaMES Operator")

	def test_flow_needs_definition_and_records_checks(self):
		with self.assertRaises(frappe.ValidationError):
			make_flow(test_method="")
		flow = make_flow()
		self.assertEqual(flow.status, so.NOT_VERIFIED)
		self.assertEqual(record_check(flow.name, "Pass", "100 of 100"), so.VERIFIED)
		self.assertEqual(record_check(flow.name, "Fail", "2 counts lost"), so.FAILED)
		check_system_oq()
		self.assertTrue(frappe.db.exists("Agent Suggestion", {"rule_key": f"system-oq:flow:{flow.name}"}))

	def test_access_review(self):
		with as_user(REVIEWER):
			review = frappe.get_doc({"doctype": "Access Review"}).insert()
			review.load_accounts()
		users = {e.user: e for e in review.entries}
		self.assertIn(TESTER, users)
		self.assertIn(so.SELF, users[REVIEWER].account_flags)
		for entry in review.entries:
			if entry.account_flags and entry.user != REVIEWER:
				entry.decision, entry.reason = "Keep", "Checked with the line manager"
		review.save()
		with as_user(REVIEWER), self.assertRaises(frappe.ValidationError):
			review.submit()  # the reviewer's own account has no decision but is flagged
		review.reload()
		own = next(
			e for e in review.entries if e.user == REVIEWER
		)  # skipcq: PTC-W0063 -- lookup: StopIteration is the intended failure signal
		own.decision, own.reason = "Keep", "Reviewed by a second reviewer"
		review.save()
		with as_user(OTHER):
			review.reload()
			for entry in review.entries:
				if entry.account_flags and not entry.decision:
					entry.decision, entry.reason = "Keep", "ok"
			review.submit()
		self.assertEqual(review.reviewer, OTHER)

	def test_test_account_expiry_and_disable(self):
		if frappe.db.exists("Test Account", TESTER):
			frappe.delete_doc("Test Account", TESTER, force=True)
		account = frappe.get_doc(
			{
				"doctype": "Test Account",
				"user": TESTER,
				"purpose": "OQ of operator role",
				"expires_on": add_days(nowdate(), -1),
			}
		).insert()
		self.assertEqual(account.enabled, 1)
		check_system_oq()
		self.assertTrue(
			frappe.db.exists("Agent Suggestion", {"rule_key": f"system-oq:test-account:{TESTER}"})
		)
		disable(account.name)
		self.assertEqual(frappe.db.get_value("User", TESTER, "enabled"), 0)
		self.assertEqual(frappe.db.get_value("Test Account", TESTER, "disabled_by"), "Administrator")
		make_user(TESTER, "FoaMES Operator")
		frappe.db.set_value("User", TESTER, "enabled", 1)

	def test_reports(self):
		_columns, rows = matrix({"doctype": "Interface Flow"})
		self.assertTrue(any(r["role"] == "FoaMES Quality" and "write" in r["rights"] for r in rows))
		_columns, results = checks({})
		self.assertTrue(results)
		self.assertTrue(all(r["result"] in (so.PASS, so.FAIL, so.WARN, so.NA) for r in results))
