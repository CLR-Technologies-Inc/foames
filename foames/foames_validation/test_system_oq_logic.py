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

"""Computerized-system OQ rules without a site: interface flows, access review flags and decisions,
test accounts, security checks and findings."""

import unittest
from datetime import date

from foames.foames_validation import system_oq as so

TODAY = date(2026, 12, 3)


class TestFlows(unittest.TestCase):
	def test_status(self):
		self.assertEqual(so.flow_status({}, TODAY), so.NOT_VERIFIED)
		ok = {"last_result": "Pass", "last_verified_on": date(2026, 6, 1), "reverify_days": 365}
		self.assertEqual(so.flow_status(ok, TODAY), so.VERIFIED)
		self.assertEqual(so.flow_status({**ok, "reverify_days": 90}, TODAY), so.DUE)
		self.assertEqual(so.flow_status({**ok, "changed_on": date(2026, 7, 1)}, TODAY), so.DUE)
		self.assertEqual(so.flow_status({**ok, "reverify_days": 0}, date(2030, 1, 1)), so.VERIFIED)
		self.assertEqual(so.flow_status({**ok, "last_result": "Fail"}, TODAY), so.FAILED)
		self.assertEqual(so.flow_status({**ok, "retired": 1}, TODAY), so.RETIRED)

	def test_definition(self):
		flow = {
			"source_system": "Filler PLC",
			"target_system": "FoaMES",
			"mechanism": "OPC UA",
			"data_carried": "Counts, states",
			"test_method": "Send a known count and compare",
		}
		self.assertEqual(so.flow_problems(flow), [])
		self.assertEqual(len(so.flow_problems({})), 5)
		self.assertEqual(len(so.flow_problems({**flow, "writes_to_other_system": 1})), 1)
		self.assertEqual(len(so.flow_problems({**flow, "mechanism": "Carrier pigeon"})), 1)


class TestAccess(unittest.TestCase):
	@staticmethod
	def user(**values):
		base = {
			"name": "ana@example.com",
			"enabled": 1,
			"roles": ["FoaMES Operator"],
			"last_login": date(2026, 11, 30),
			"creation": date(2025, 1, 1),
		}
		base.update(values)
		return base

	def test_clean_account(self):
		self.assertEqual(so.access_flags(self.user(), TODAY), [])

	def test_flags(self):
		self.assertIn(so.DORMANT, so.access_flags(self.user(last_login=date(2026, 1, 1)), TODAY))
		self.assertIn(so.NEVER_LOGGED_IN, so.access_flags(self.user(last_login=None), TODAY))
		self.assertNotIn(
			so.NEVER_LOGGED_IN, so.access_flags(self.user(last_login=None, creation=date(2026, 12, 1)), TODAY)
		)
		self.assertIn(so.PRIVILEGED, so.access_flags(self.user(roles=["System Manager"]), TODAY))
		self.assertIn(so.NO_ROLES, so.access_flags(self.user(roles=[]), TODAY))
		for name in (
			"admin@example.com",
			"test2@example.com",
			"shared.line1@example.com",
			"operator@example.com",
		):
			self.assertIn(so.GENERIC, so.access_flags(self.user(name=name), TODAY), name)
		self.assertNotIn(so.GENERIC, so.access_flags(self.user(name="testa.rossi@example.com"), TODAY))
		self.assertIn(so.TEST_ACCOUNT, so.access_flags(self.user(), TODAY, {"ana@example.com"}))
		self.assertIn(so.DISABLED_WITH_KEY, so.access_flags(self.user(enabled=0, api_key=True), TODAY))
		self.assertEqual(so.access_flags(self.user(enabled=0), TODAY), [])
		self.assertIn(so.SELF, so.access_flags(self.user(), TODAY, reviewer="ana@example.com"))

	def test_review_problems(self):
		entries = [
			{"user": "a@x", "flags": "Dormant"},
			{"user": "b@x", "flags": "Dormant", "decision": "Keep"},
			{"user": "c@x", "flags": "Dormant", "decision": "Keep", "reason": "Seasonal shift"},
			{"user": "d@x", "flags": "", "decision": "Disable"},
			{"user": "rev@x", "flags": "Reviewer's Own Account", "decision": "Keep", "reason": "me"},
			{"user": "e@x", "flags": "", "decision": "Maybe"},
		]
		problems = so.review_problems(entries, "rev@x")
		self.assertEqual(len(problems), 4, problems)
		self.assertEqual(
			so.review_problems([{"user": "rev@x", "flags": ["Reviewer's Own Account"]}], "rev@x")[0][:6],
			"rev@x:",
		)


class TestTestAccounts(unittest.TestCase):
	def test_problem(self):
		self.assertIsNone(so.test_account_problem({"user": "t", "enabled": 0}, TODAY))
		self.assertIsNone(
			so.test_account_problem({"user": "t", "enabled": 1, "expires_on": "2026-12-31"}, TODAY)
		)
		self.assertIn(
			"expired", so.test_account_problem({"user": "t", "enabled": 1, "expires_on": "2026-12-01"}, TODAY)
		)
		self.assertIn("no expiry", so.test_account_problem({"user": "t", "enabled": 1}, TODAY))


class TestSecurityChecks(unittest.TestCase):
	def test_good_site(self):
		site = {
			"password_policy": True,
			"minimum_password_score": 3,
			"two_factor": True,
			"session_expiry": "08:00",
			"login_attempts": 5,
			"lockout_seconds": 300,
			"https": True,
			"webhook_secret_set": True,
			"read_only_mode": True,
			"signer_must_differ": True,
			"system_managers": 2,
			"administrator_enabled": True,
			"administrator_last_login": None,
			"dormant_users": [],
			"test_accounts_enabled": [],
			"disabled_with_api_key": [],
			"policy_admins_who_sign": [],
		}
		results = {c["key"]: c["result"] for c in so.security_checks(site)}
		self.assertTrue(all(r == so.PASS for r in results.values()), results)
		self.assertEqual(len(results), 14)

	def test_bad_site(self):
		site = {
			"password_policy": False,
			"session_expiry": "170:00",
			"login_attempts": 0,
			"https": False,
			"read_only_mode": False,
			"writable_connectors": ["ERPNext"],
			"signer_must_differ": False,
			"test_accounts_enabled": ["qa-test@example.com"],
		}
		results = {c["key"]: c["result"] for c in so.security_checks(site)}
		self.assertEqual(results["password-policy"], so.FAIL)
		self.assertEqual(results["session-expiry"], so.WARN)
		self.assertEqual(results["login-attempts"], so.FAIL)
		self.assertEqual(results["https"], so.FAIL)
		self.assertEqual(results["read-only"], so.WARN)
		self.assertEqual(results["second-person"], so.FAIL)
		self.assertEqual(results["test-accounts"], so.FAIL)
		self.assertNotIn("two-factor", results)  # not read: not checked

	def test_oq_criteria(self):
		rows = so.security_oq_criteria()
		self.assertGreaterEqual(len(rows), 10)
		self.assertTrue(all(r["check_type"] == "Pass/Fail" and r["criterion"] and r["method"] for r in rows))


class TestFindings(unittest.TestCase):
	def test_findings(self):
		flows = [
			{"name": "IF-1", "last_result": "Fail", "last_verified_on": date(2026, 11, 1)},
			{
				"name": "IF-2",
				"last_result": "Pass",
				"last_verified_on": date(2026, 11, 1),
				"reverify_days": 365,
			},
		]
		accounts = [{"name": "t@x", "user": "t@x", "enabled": 1, "expires_on": date(2026, 11, 1)}]
		keys = {f["rule_key"]: f for f in so.findings(flows, accounts, date(2026, 1, 1), TODAY)}
		self.assertIn("system-oq:flow:IF-1", keys)
		self.assertNotIn("system-oq:flow:IF-2", keys)
		self.assertEqual(keys["system-oq:test-account:t@x"]["severity"], "Critical")
		self.assertIn("system-oq:access-review", keys)
		self.assertNotIn(
			"system-oq:access-review",
			{f["rule_key"] for f in so.findings([], [], date(2026, 11, 1), TODAY)},
		)


if __name__ == "__main__":
	unittest.main()
