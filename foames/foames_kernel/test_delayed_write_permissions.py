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

"""Real-site regression coverage for permissions at delayed execution time.

These actions only modify synthetic Machine records; they never call another system.
Run with bench on Frappe v15/v16, not with a stand-in permission engine.
"""

import json
from unittest.mock import patch

import frappe
from frappe.permissions import add_user_permission
from frappe.utils.password import update_password

from foames.foames_kernel import write_gate
from foames.foames_kernel import write_policy as policy
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import as_user, enforcing_roles, make_machine, make_user

PASSWORD = "Delayed-Permission-Test-7!x"


def change_machine_title(machine, title):
	"""A role-guarded action whose document save also enforces Machine User Permissions."""
	frappe.only_for("FoaMES Engineer")
	doc = frappe.get_doc("Machine", machine)
	doc.check_permission("write")
	doc.title = title
	doc.save()
	return {"executed_as": frappe.session.user, "machine": machine}


def change_then_fail(machine, title):
	change_machine_title(machine, title)
	# Establish that a real database change happened before the handler failed.
	if frappe.db.get_value("Machine", machine, "title") != title:
		raise AssertionError("Synthetic action did not write its test value")
	raise RuntimeError("Synthetic handler failed after writing")


class TestDelayedWritePermissions(IntegrationTestCase):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self.previous_user = None
		self.users = None
		self.machines = None
		self.connector = None
		self.settings = None
		self.requester = None
		self.signer = None

	def setUp(self):
		super().setUp()
		self.previous_user = frappe.session.user
		self.users = []
		self.machines = []
		self.connector = "T-DELAY-" + frappe.generate_hash(length=8).upper()
		self.settings = {
			field: frappe.db.get_single_value(write_gate.SETTINGS, field)
			for field in write_gate.SETTINGS_FIELDS
		}
		self.addCleanup(self.cleanup_records)
		frappe.set_user("Administrator")
		for field, value in {
			"read_only_mode": 1,
			"read_only_action": policy.QUEUE,
			"new_connectors_read_only": 1,
			"sign_off_role": "FoaMES Supervisor",
			"require_second_person": 1,
		}.items():
			frappe.db.set_single_value(write_gate.SETTINGS, field, value)
		for suffix in ("A", "B"):
			name = self.connector + "-" + suffix
			self.machines.append(name)
			make_machine(name, title="Original " + suffix)
		self.requester = self.connector.lower() + "-requester@example.com"
		self.signer = self.connector.lower() + "-signer@example.com"
		for user, roles in (
			(self.requester, ("FoaMES Engineer",)),
			(self.signer, ("FoaMES Supervisor", "FoaMES Engineer")),
		):
			self.users.append(user)
			make_user(user, *roles)
		update_password(self.signer, PASSWORD)
		actions = patch.object(
			write_gate,
			"registered_actions",
			return_value={
				"test.change": f"{__name__}.change_machine_title",
				"test.fail": f"{__name__}.change_then_fail",
			},
		)
		actions.start()
		self.addCleanup(actions.stop)

	def cleanup_records(self):
		"""Remove only this test's records and restore settings even if a test committed or failed."""
		frappe.set_user("Administrator")
		try:
			for doctype in (write_gate.PENDING, write_gate.AUDIT, write_gate.POLICY):
				frappe.db.delete(doctype, {"connector": self.connector})
			for user in self.users:
				frappe.db.delete("User Permission", {"user": user})
			for machine in self.machines:
				if frappe.db.exists("Machine", machine):
					frappe.delete_doc("Machine", machine, ignore_permissions=True, force=True)
			for user in self.users:
				if frappe.db.exists("User", user):
					frappe.delete_doc("User", user, ignore_permissions=True, force=True)
		finally:
			for field, value in self.settings.items():
				frappe.db.set_single_value(write_gate.SETTINGS, field, value)
			frappe.db.commit()  # nosemgrep -- test cleanup must survive the gate's explicit commits
			frappe.set_user(self.previous_user)

	def hold(self, action="test.change"):
		with as_user(self.requester), enforcing_roles():
			frappe.only_for("FoaMES Engineer")
			frappe.get_doc("Machine", self.machines[1]).check_permission("write")
			answer = write_gate.request_write(
				self.connector, action, {"machine": self.machines[1], "title": "Delayed result"}
			)
		self.assertEqual(answer["status"], policy.AWAITING)
		self.assertEqual(frappe.db.get_value("Machine", self.machines[1], "title"), "Original B")
		return answer["pending_write"]

	def sign(self, pending):
		with as_user(self.signer), enforcing_roles():
			answer = write_gate.sign_pending_write(
				pending, policy.APPROVE, "Reviewed synthetic request", PASSWORD
			)
			self.assertEqual(frappe.session.user, self.signer)
		return answer

	def assert_failed(self, pending):
		self.assertEqual(frappe.db.get_value(write_gate.PENDING, pending, "status"), policy.FAILED)
		self.assertEqual(frappe.db.get_value("Machine", self.machines[1], "title"), "Original B")
		entry = frappe.get_doc(
			write_gate.AUDIT, {"pending_write": pending, "event": policy.EVENT_EXECUTION_FAILED}
		)
		self.assertEqual(entry.user, self.signer)
		self.assertTrue(entry.reason)
		self.assertFalse(
			frappe.db.exists(write_gate.AUDIT, {"pending_write": pending, "event": policy.EVENT_EXECUTED})
		)

	def test_approved_action_uses_requester_permissions_and_restores_signer(self):
		pending = self.hold()
		self.assertEqual(self.sign(pending)["status"], policy.EXECUTED)
		result = json.loads(frappe.db.get_value(write_gate.PENDING, pending, "result"))
		self.assertEqual(result["executed_as"], self.requester)
		self.assertEqual(frappe.db.get_value("Machine", self.machines[1], "title"), "Delayed result")

	def test_role_revoked_after_hold_is_not_inherited_from_signer(self):
		pending = self.hold()
		user = frappe.get_doc("User", self.requester)
		user.set("roles", [])
		user.save(ignore_permissions=True)
		frappe.clear_cache(user=self.requester)
		self.assertEqual(self.sign(pending)["status"], policy.FAILED)
		self.assert_failed(pending)

	def test_machine_scope_narrowed_after_hold_denies_other_area(self):
		pending = self.hold()
		add_user_permission("Machine", self.machines[0], self.requester)
		frappe.clear_cache(user=self.requester)
		with as_user(self.requester), enforcing_roles():
			self.assertTrue(frappe.get_doc("Machine", self.machines[0]).has_permission("write"))
			self.assertFalse(frappe.get_doc("Machine", self.machines[1]).has_permission("write"))
		self.assertEqual(self.sign(pending)["status"], policy.FAILED)
		self.assert_failed(pending)

	def test_handler_failure_rolls_back_its_write_and_preserves_execution_audit(self):
		pending = self.hold(action="test.fail")
		self.assertEqual(self.sign(pending)["status"], policy.FAILED)
		self.assert_failed(pending)
		self.assertIn("Synthetic handler failed", frappe.db.get_value(write_gate.PENDING, pending, "error"))
