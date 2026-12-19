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

"""MCP wire regressions using real Frappe roles, User Permissions and tool methods."""

import json
from unittest.mock import Mock

import frappe
from frappe.permissions import add_user_permission

from foames.foames_mcp import api
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import as_user, enforcing_roles, make_machine, make_user


class TestMCPWirePermissions(IntegrationTestCase):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self.previous_user = None
		self.users = None
		self.machines = None
		self.prefix = None
		self.server = None
		self.dispatch = None
		self.request_id = None

	def setUp(self):
		super().setUp()
		self.previous_user = frappe.session.user
		self.users = []
		self.machines = []
		self.prefix = "T-MCP-PERM-" + frappe.generate_hash(length=8).upper()
		self.addCleanup(self.cleanup_records)
		frappe.set_user("Administrator")
		for suffix in ("A", "B"):
			machine = self.prefix + "-" + suffix
			user = self.prefix.lower() + "-" + suffix.lower() + "@example.com"
			self.machines.append(machine)
			self.users.append(user)
			make_machine(machine, title="Scoped operational detail " + suffix)
			make_user(user, "FoaMES Operator")
			add_user_permission("Machine", machine, user)
		self.server = api.get_server()
		self.dispatch = Mock(wraps=self.server.call)
		self.server.call = self.dispatch
		self.request_id = 0

	def cleanup_records(self):
		frappe.set_user("Administrator")
		try:
			for user in self.users:
				frappe.db.delete("User Permission", {"user": user})
			for machine in self.machines:
				if frappe.db.exists("Machine", machine):
					frappe.delete_doc("Machine", machine, ignore_permissions=True, force=True)
			for user in self.users:
				if frappe.db.exists("User", user):
					frappe.delete_doc("User", user, ignore_permissions=True, force=True)
		finally:
			frappe.db.commit()  # nosemgrep -- remove only this fixture if another test boundary committed
			frappe.set_user(self.previous_user)

	def wire(self, name, arguments=None, method="tools/call"):
		self.request_id += 1
		request = {
			"jsonrpc": "2.0",
			"id": self.request_id,
			"method": method,
			"params": {"name": name, "arguments": arguments or {}},
		}
		return json.loads(self.server.handle_text(json.dumps(request)))

	def test_one_server_rechecks_scope_between_readers_and_after_denials(self):
		for index in (0, 1, 0):
			with as_user(self.users[index]), enforcing_roles():
				response = self.wire("foames_list_machines")["result"]
				self.assertFalse(response["isError"])
				rows = json.loads(response["content"][0]["text"])
				self.assertEqual({row["name"] for row in rows}, {self.machines[index]})
				denied = self.wire("foames_get_machine", {"machine": self.machines[1 - index]})["result"]
				self.assertTrue(denied["isError"])
				allowed = self.wire("foames_get_machine", {"machine": self.machines[index]})["result"]
				self.assertFalse(allowed["isError"])
				self.assertEqual(allowed["structuredContent"]["name"], self.machines[index])
				self.assertEqual(frappe.session.user, self.users[index])

	def test_forbidden_and_missing_record_wire_errors_do_not_reveal_operational_state(self):
		missing_name = self.prefix + "-MISSING"
		with as_user(self.users[0]), enforcing_roles():
			forbidden = self.wire("foames_get_machine", {"machine": self.machines[1]})["result"]
			missing = self.wire("foames_get_machine", {"machine": missing_name})["result"]
		for result in (forbidden, missing):
			self.assertTrue(result["isError"])
			self.assertNotIn("structuredContent", result)
			self.assertNotIn("Scoped operational detail B", json.dumps(result))
			self.assertNotIn("counts_last_24h", json.dumps(result))
		self.assertEqual(
			forbidden["content"][0]["text"].replace(self.machines[1], "TARGET"),
			missing["content"][0]["text"].replace(missing_name, "TARGET"),
		)

	def test_injected_arguments_and_arbitrary_rpc_method_never_dispatch(self):
		with as_user(self.users[0]), enforcing_roles():
			for extra in (
				{"ignore_permissions": True},
				{"method": "frappe.client.set_value"},
				{"cmd": "frappe.client.get"},
			):
				response = self.wire("foames_get_machine", {"machine": self.machines[0], **extra})
				self.assertEqual(response["error"]["code"], -32602)
			response = self.wire(
				"foames_get_machine", {"machine": self.machines[0]}, method="frappe.client.get"
			)
			self.assertEqual(response["error"]["code"], -32601)
		self.dispatch.assert_not_called()
