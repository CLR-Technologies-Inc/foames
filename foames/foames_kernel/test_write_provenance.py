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

"""The PROV export of a signed write on a site, and the permissions it keeps.

bench --site <site> run-tests --app foames --module foames.foames_kernel.test_write_provenance
"""

from unittest.mock import patch

import frappe

from foames.foames_kernel import write_gate
from foames.foames_kernel import write_policy as policy
from foames.foames_kernel.test_write_gate import AGENT, OPERATOR, PASSWORD, SIGNER, make_user, set_mode
from foames.foames_kernel.write_provenance import get_write_provenance
from foames.foames_mes.doctype.oee_period.test_oee_period import make_machine
from foames.tests_compat import IntegrationTestCase

OUTSIDER = "foames-prov-outsider@example.com"
GATED = ("Pending Write", "Write Audit Log", "Connector Write Policy")


def record_setpoint(value: str):
	return {"recorded": value}


ACTIONS = {"test.prov": f"{__name__}.record_setpoint"}


def export_as(user, name, fmt="prov-json"):
	frappe.set_user(user)
	try:
		return get_write_provenance(name, fmt)
	finally:
		frappe.set_user("Administrator")


class TestWriteProvenance(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		for doctype in GATED:
			frappe.db.delete(doctype)
		make_user(SIGNER, ["FoaMES Supervisor"])
		make_user(OPERATOR, ["FoaMES Operator"])
		make_user(AGENT, ["FoaMES Operator"])
		make_user(OUTSIDER, [])
		set_mode()

	def tearDown(self):
		frappe.set_user("Administrator")
		# The gate commits as it holds and signs, so clean up what outlives the rollback.
		for doctype in GATED:
			frappe.db.delete(doctype)
		frappe.db.delete("User Permission", {"user": OPERATOR})
		frappe.db.delete("Machine", {"name": ("like", "T-RO-PROV-%")})
		set_mode(read_only_mode=0, new_connectors_read_only=0)
		frappe.db.commit()  # nosemgrep
		super().tearDown()

	def signed_write(self, context=None):
		with patch.object(write_gate, "registered_actions", return_value=ACTIONS):
			frappe.set_user(AGENT)
			try:
				answer = write_gate.request_write(
					"TEST_PROV",
					"test.prov",
					{"value": "setpoint 42"},
					context=context or {"work_order": "WO-PROV-1"},
				)
			finally:
				frappe.set_user("Administrator")
			frappe.set_user(SIGNER)
			try:
				result = write_gate.sign_pending_write(
					answer["pending_write"], policy.APPROVE, "Checked against the work order", PASSWORD
				)
			finally:
				frappe.set_user("Administrator")
		self.assertEqual(result["status"], policy.EXECUTED)
		return answer["pending_write"]

	def test_chain_from_request_to_signature_to_result(self):
		name = self.signed_write()
		doc = get_write_provenance(name)
		pending = f"site:pending-write/{name}"
		entity = doc["entity"][pending]
		self.assertEqual(entity["foames:workOrder"], "WO-PROV-1")
		self.assertTrue(entity["foames:auditIncluded"])
		self.assertEqual(
			entity["foames:payloadHash"], frappe.db.get_value("Pending Write", name, "payload_hash")
		)
		self.assertEqual(
			doc["entity"][pending + "#signature"]["foames:signatureHash"],
			frappe.db.get_value("Pending Write", name, "signature_hash"),
		)
		self.assertIn(pending + "#result", doc["entity"])
		self.assertIn(f"site:user/{AGENT}", doc["agent"])
		self.assertIn(f"site:user/{SIGNER}", doc["agent"])
		audit = {
			row.name: row.entry_hash
			for row in frappe.get_all(
				"Write Audit Log", filters={"pending_write": name}, fields=["name", "entry_hash"]
			)
		}
		for part in ("request", "sign-off", "execution"):
			activity = doc["activity"][f"{pending}#{part}"]
			entry = activity["foames:auditEntry"]["$"].rsplit("/", 1)[1]
			self.assertEqual(activity["foames:entryHash"], audit[entry])

	def test_export_is_read_only(self):
		name = self.signed_write()
		before = frappe.db.count("Write Audit Log")
		get_write_provenance(name)
		get_write_provenance(name, "prov-n")
		self.assertEqual(frappe.db.count("Write Audit Log"), before)
		self.assertTrue(write_gate.verify_audit_trail()["intact"])

	def test_prov_n_text(self):
		name = self.signed_write()
		text = get_write_provenance(name, "prov-n")
		self.assertTrue(text.startswith("document\n"))
		self.assertIn(f"wasAttributedTo(site:pending-write/{name}, site:user/{AGENT})", text)

	def test_reader_without_the_audit_log_gets_the_record_only(self):
		name = self.signed_write()
		doc = export_as(OPERATOR, name)
		pending = f"site:pending-write/{name}"
		self.assertFalse(doc["entity"][pending]["foames:auditIncluded"])
		self.assertIn(pending + "#sign-off", doc["activity"])
		self.assertNotIn("foames:auditEntry", doc["activity"][pending + "#request"])

	def test_reader_without_read_on_pending_write_is_refused(self):
		name = self.signed_write()
		with self.assertRaises(frappe.PermissionError):
			export_as(OUTSIDER, name)

	def test_missing_write_looks_like_an_unreadable_one(self):
		with self.assertRaises(frappe.PermissionError):
			get_write_provenance("PW-9999999")

	def test_write_about_a_machine_outside_the_readers_scope_is_not_found(self):
		allowed = make_machine("T-RO-PROV-A").name
		other = make_machine("T-RO-PROV-B").name
		name = self.signed_write({"machine": other, "work_order": "WO-PROV-2"})
		frappe.get_doc(
			{"doctype": "User Permission", "user": OPERATOR, "allow": "Machine", "for_value": allowed}
		).insert(ignore_permissions=True)
		with self.assertRaises(frappe.PermissionError):
			export_as(OPERATOR, name)

	def test_write_about_a_deleted_machine_follows_the_readers_machine_scope(self):
		allowed = make_machine("T-RO-PROV-A").name
		gone = make_machine("T-RO-PROV-C").name
		name = self.signed_write({"machine": gone, "work_order": "WO-PROV-3"})
		frappe.db.delete("Machine", {"name": gone})
		doc = export_as(OPERATOR, name)
		self.assertEqual(doc["entity"][f"site:pending-write/{name}"]["foames:workOrder"], "WO-PROV-3")
		# Any User Permission narrows the reader, even one scoped to another DocType: the deleted
		# machine's links can no longer be checked.
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": OPERATOR,
				"allow": "Machine",
				"for_value": allowed,
				"apply_to_all_doctypes": 0,
				"applicable_for": "Machine Event",
			}
		).insert(ignore_permissions=True)
		with self.assertRaises(frappe.PermissionError):
			export_as(OPERATOR, name)

	def test_unknown_format_is_refused(self):
		name = self.signed_write()
		with self.assertRaises(frappe.ValidationError):
			get_write_provenance(name, "turtle")
