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

"""ISO 23247 support on a Frappe site: OME descriptors and the conformance check, the QIF results
import and the AutomationML export and import."""

import os

import frappe
from frappe.utils import add_to_date, get_datetime, now_datetime

from foames.foames_kernel import twin
from foames.foames_mes.api import record_events
from foames.foames_mes.qif_import import import_qif_results
from foames.foames_topology import api as topology_api
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import make_machine

QIF_FIXTURE = os.path.join(
	os.path.dirname(__file__), "..", "foames_mes", "test_data", "qif_results_sample.qif"
)
AML_FIXTURE = os.path.join(
	os.path.dirname(__file__), "..", "foames_topology", "test_data", "automationml_line.aml"
)


def read(path: str) -> str:
	with open(path, encoding="utf-8") as handle:
		return handle.read()


class TestDescriptors(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")

	def test_machine_fields_and_derived_values(self):
		make_machine("T-TWIN-1", source_id="t-twin-1")
		frappe.db.set_value("Machine", "T-TWIN-1", "last_seen", now_datetime())
		make_machine("T-TWIN-2", ome_type="Process", ome_identifier="ASSET-9", twin_level="Digital Model")
		found = {d["name"]: d for d in twin.get_ome_descriptors("Machine")}
		one, two = found["T-TWIN-1"], found["T-TWIN-2"]
		self.assertEqual((one["ome_type"], one["twin_level"]), ("Equipment", "Digital Shadow"))
		self.assertEqual(one["sync_source"], "machine events (t-twin-1)")
		self.assertEqual(
			(two["ome_type"], two["identifier"], two["twin_level"]), ("Process", "ASSET-9", "Digital Model")
		)

	def test_conformance_check(self):
		make_machine("T-TWIN-3", source_id="t-twin-3")
		frappe.db.set_value("Machine", "T-TWIN-3", "last_seen", add_to_date(now_datetime(), hours=-2))
		make_machine("T-TWIN-4")
		result = twin.check_twin_conformance("Machine")
		rules = {(f["name"], f["rule"]) for f in result["findings"]}
		self.assertIn(("T-TWIN-3", "stale"), rules)
		self.assertIn(("T-TWIN-3", "no-cross-system-link"), rules)
		# Machine fills source_id from its code, so a new machine names a path and waits for data.
		self.assertIn(("T-TWIN-4", "never-synced"), rules)
		self.assertGreaterEqual(result["summary"]["elements"], 2)

	def test_unknown_doctype_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			twin.get_ome_descriptors("User")

	def test_mcp_tools(self):
		self.assertEqual(
			[t.name for t in twin.mcp_tools()],
			["foames_get_ome_descriptors", "foames_check_twin_conformance"],
		)


class TestQifImport(IntegrationTestCase):
	def test_import_records_measurements_once(self):
		make_machine("T-QIF-1", source_id="t-qif-1")
		dry = import_qif_results("T-QIF-1", qif=read(QIF_FIXTURE), dry_run=1)
		self.assertEqual(len(dry["events"]), 3)
		self.assertEqual(frappe.db.count("Machine Event", {"machine": "T-QIF-1"}), 0)
		first = import_qif_results("T-QIF-1", qif=read(QIF_FIXTURE))
		self.assertEqual(len(first["accepted"]), 3)
		self.assertEqual(len(first["skipped"]), 1)
		event = frappe.get_doc(
			"Machine Event", {"machine": "T-QIF-1", "measurement_name": "Bore diameter", "unit_id": "SN-0042"}
		)
		self.assertEqual(event.event_type, "Measurement")
		self.assertEqual(event.unit_type, "Serial")
		again = import_qif_results("T-QIF-1", qif=read(QIF_FIXTURE))
		self.assertEqual(again["accepted"], [])
		self.assertEqual({r["reason"] for r in again["rejected"]}, {"duplicate event id"})

	def test_machine_without_source_id_is_refused(self):
		make_machine("T-QIF-2")
		# Machine fills source_id from its code on save; clear it underneath to reach the guard.
		frappe.db.set_value("Machine", "T-QIF-2", "source_id", "")
		with self.assertRaises(frappe.ValidationError):
			import_qif_results("T-QIF-2", qif=read(QIF_FIXTURE))

	def test_machine_whose_source_id_resolves_elsewhere_is_refused(self):
		make_machine("T-QIF-5", source_id="t-qif-5-gateway")
		make_machine("T-QIF-4", source_id="T-QIF-5")
		frappe.db.set_value("Machine", "T-QIF-4", "disabled", 1)
		# The intake would resolve "T-QIF-5" to the enabled machine of that name.
		with self.assertRaises(frappe.ValidationError):
			import_qif_results("T-QIF-4", qif=read(QIF_FIXTURE))
		self.assertEqual(frappe.db.count("Machine Event", {"machine": "T-QIF-5"}), 0)


class TestLastSeen(IntegrationTestCase):
	def test_last_seen_only_moves_forward_and_ignores_system_events(self):
		make_machine("T-SEEN-1", source_id="t-seen-1")
		now = now_datetime().replace(microsecond=0)
		earlier = add_to_date(now, hours=-3)
		record_events(
			[{"machine": "t-seen-1", "type": "State", "state": "Running", "timestamp": now.isoformat()}]
		)
		record_events([{"machine": "t-seen-1", "type": "Message", "timestamp": earlier.isoformat()}])
		self.assertEqual(get_datetime(frappe.db.get_value("Machine", "T-SEEN-1", "last_seen")), now)
		frappe.get_doc(
			{
				"doctype": "Machine Event",
				"machine": "T-SEEN-1",
				"event_type": "State",
				"state": "Unknown",
				"source": "System",
				"timestamp": add_to_date(now, minutes=15),
			}
		).insert(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("Machine", "T-SEEN-1", "status"), "Unknown")
		self.assertEqual(get_datetime(frappe.db.get_value("Machine", "T-SEEN-1", "last_seen")), now)


class TestAutomationML(IntegrationTestCase):
	def test_import_then_export(self):
		result = topology_api.import_automationml(aml=read(AML_FIXTURE), provider="t-aml")
		self.assertEqual(result["inserted"], 6)  # four assets, two links
		self.assertEqual([r["id"] for r in result["unreadable"]], ["dangling"])
		robot = frappe.get_doc("Topology Asset", "aml:Plant/Line 1/Robot R1")
		self.assertEqual(
			(robot.kind, robot.provider, robot.parent_asset), ("Machine", "t-aml", "aml:Plant/Line 1")
		)
		text = topology_api.get_automationml(provider="t-aml")
		self.assertIn("aml:Plant/Line 1/Robot R1", text)
		self.assertIn('SchemaVersion="3.0"', text)

	def test_retire_is_refused_while_items_are_unreadable(self):
		with self.assertRaises(frappe.ValidationError):
			topology_api.import_automationml(aml=read(AML_FIXTURE), provider="t-aml-retire", retire_missing=1)
		self.assertFalse(frappe.db.exists("Topology Asset", {"provider": "t-aml-retire"}))

	def test_reimport_keeps_link_evidence(self):
		topology_api.import_automationml(aml=read(AML_FIXTURE), provider="t-aml-keep")
		link = frappe.get_all("Topology Link", filters={"provider": "t-aml-keep"}, pluck="name")[0]
		seen = now_datetime().replace(microsecond=0)
		frappe.db.set_value("Topology Link", link, {"status": "OK", "last_seen": seen})
		topology_api.import_automationml(aml=read(AML_FIXTURE), provider="t-aml-keep")
		table = frappe.qb.DocType("Topology Link")
		row = (
			frappe.qb.from_(table)
			.select(table.status, table.last_seen)
			.where(table.name == link)
			.run(as_dict=True)[0]
		)
		self.assertEqual((row.status, get_datetime(row.last_seen)), ("OK", seen))

	def test_dry_run_writes_nothing(self):
		result = topology_api.import_automationml(aml=read(AML_FIXTURE), provider="t-aml-dry", dry_run=1)
		self.assertEqual(len(result["report"]["assets"]), 4)
		self.assertFalse(frappe.db.exists("Topology Asset", {"provider": "t-aml-dry"}))
