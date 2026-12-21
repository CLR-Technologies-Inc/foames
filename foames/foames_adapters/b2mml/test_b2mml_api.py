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


"""Site tests for the B2MML connector: export from records, import into Machines and schedules."""

import os

import frappe

from foames.foames_adapters.b2mml import api, b2mml
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import as_user, enforcing_roles, extra_hooks, make_machine, make_user

DATA = os.path.join(os.path.dirname(__file__), "test_data")
TAKEN = []


def data(name):
	with open(os.path.join(DATA, name), encoding="utf-8") as handle:
		return handle.read()


def take_material(doc, apply):
	"""A stand-in for an ERP adapter registered under foames_b2mml_import."""
	TAKEN.append((len(doc.material_definitions), apply))
	return {"definitions": len(doc.material_definitions)}


def failing_hook(doc, apply):
	"""An adapter that writes, then fails; its write must be undone and its error reported."""
	frappe.get_doc({"doctype": "ToDo", "description": "b2mml failing hook wrote this"}).insert(
		ignore_permissions=True
	)
	raise RuntimeError("ERP unreachable")


TOP_LEVEL_LASER = (
	'<EquipmentInformation xmlns="http://www.mesa.org/xml/B2MML"><ID>P</ID>'
	"<Equipment><ID>LASER-1</ID><EquipmentLevel>WorkCell</EquipmentLevel></Equipment>"
	"</EquipmentInformation>"
)


class TestB2MMLExport(IntegrationTestCase):
	def test_equipment_export_groups_machines_by_line(self):
		make_machine("B2M-PRESS", title="Press 1", line="B2M-LINE", machine_type="Press", manufacturer="Acme")
		make_machine("B2M-LOOSE", title="Bench")
		text = api.export_b2mml("equipment")
		doc = b2mml.parse(text)
		lines = {e.id: e for e in doc.equipment}
		self.assertIn("B2M-LINE", lines)
		press = {c.id: c for c in lines["B2M-LINE"].children}["B2M-PRESS"]
		self.assertEqual(press.class_ids, ["Press"])
		self.assertIn("Manufacturer", [p.id for p in press.properties])
		self.assertIn("B2M-LOOSE", lines)

	def test_line_filter_and_bare_element(self):
		make_machine("B2M-A1", line="B2M-ONLY")
		make_machine("B2M-B1", line="B2M-OTHER")
		text = api.export_b2mml("equipment", verb="", line="B2M-ONLY")
		self.assertTrue(text.split("\n", 1)[1].startswith("<EquipmentInformation"))
		ids = [e.id for top in b2mml.parse(text).equipment for e, _p in top.walk()]
		self.assertEqual(ids, ["B2M-ONLY", "B2M-A1"])

	def test_personnel_needs_system_manager(self):
		make_user("b2mml-operator@example.com", "FoaMES Operator")
		with (
			as_user("b2mml-operator@example.com"),
			enforcing_roles(),
			self.assertRaises(frappe.PermissionError),
		):
			api.export_b2mml("personnel")
		doc = b2mml.parse(api.export_b2mml("personnel"))
		self.assertIn("FoaMES Operator", [c.id for c in doc.personnel_classes])
		person = {p.id: p for p in doc.persons}["b2mml-operator@example.com"]
		self.assertEqual(person.class_ids, ["FoaMES Operator"])

	def test_import_needs_an_engineer(self):
		make_user("b2mml-operator@example.com", "FoaMES Operator")
		with (
			as_user("b2mml-operator@example.com"),
			enforcing_roles(),
			self.assertRaises(frappe.PermissionError),
		):
			api.import_b2mml(data("equipment_v0401.xml"), apply=0)

	def test_schedule_export_needs_a_schedule(self):
		with self.assertRaises(frappe.PermissionError):
			api.export_b2mml("operations_schedule", schedule="PSCH-DOES-NOT-EXIST")

	def test_unknown_information_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			api.export_b2mml("orders")


class TestB2MMLImport(IntegrationTestCase):
	def test_preview_writes_nothing(self):
		result = api.import_b2mml(data("equipment_v0401.xml"))
		self.assertFalse(result["applied"])
		self.assertIn("LASER-1", result["created"])
		self.assertFalse(frappe.db.exists("Machine", "LASER-1"))

	def test_apply_creates_machines_then_a_draft_schedule(self):
		result = api.import_b2mml(data("equipment_v0401.xml"), apply=1)
		self.assertEqual(result["created"], ["LASER-1"])
		machine = frappe.get_doc("Machine", "LASER-1")
		self.assertEqual((machine.line, machine.machine_type), ("LINE-2", "Laser"))
		self.assertEqual(machine.ideal_cycle_seconds, 12.5)

		again = api.import_b2mml(data("equipment_v0401.xml"), apply=1)
		self.assertEqual(again["updated"], ["LASER-1"])

		result = api.import_b2mml(data("operations_schedule_v0600.xml"), apply=1)
		self.assertTrue(result["schedule"])
		schedule = frappe.get_doc("Production Schedule", result["schedule"])
		self.assertEqual(schedule.status, "Draft")
		self.assertEqual(len(schedule.jobs), 3)
		self.assertEqual(schedule.jobs[0].machines, "LASER-1")
		self.assertTrue(any("LASER-9" in w for w in result["warnings"]))

		exported = b2mml.parse(api.export_b2mml("operations_schedule", schedule=schedule.name))
		self.assertEqual([r.id for r in exported.schedules[0].requests], ["WO-1001", "WO-1002"])

		retried = api.import_b2mml(data("operations_schedule_v0600.xml"), apply=1)
		self.assertEqual(retried["schedule"], schedule.name)
		self.assertTrue(any("already holds" in w for w in retried["warnings"]))

		schedule.get_operations(replace=1)
		refreshed = frappe.get_doc("Production Schedule", schedule.name)
		self.assertEqual(len([row for row in refreshed.jobs if row.source == "B2MML"]), 3)

	def test_equipment_moved_to_the_top_level_leaves_its_line(self):
		api.import_b2mml(data("equipment_v0401.xml"), apply=1)
		self.assertEqual(frappe.db.get_value("Machine", "LASER-1", "line"), "LINE-2")
		api.import_b2mml(TOP_LEVEL_LASER, apply=1)
		self.assertFalse(frappe.db.get_value("Machine", "LASER-1", "line"))
		self.assertEqual(frappe.db.get_value("Machine", "LASER-1", "ideal_cycle_seconds"), 12.5)

	def test_material_goes_to_the_hooks(self):
		text = (
			'<MaterialInformation xmlns="http://www.mesa.org/xml/B2MML"><ID>M</ID>'
			"<MaterialDefinition><ID>BRACKET-A</ID></MaterialDefinition></MaterialInformation>"
		)
		result = api.import_b2mml(text)
		self.assertTrue(any("foames_b2mml_import" in w for w in result["warnings"]))
		TAKEN.clear()
		with extra_hooks(foames_b2mml_import=[f"{__name__}.take_material"]):
			result = api.import_b2mml(text, apply=0)
		self.assertEqual(TAKEN, [(1, False)])
		self.assertEqual(result["hooks"][0]["result"], {"definitions": 1})

	def test_personnel_classes_alone_go_to_the_hooks(self):
		text = (
			'<PersonnelInformation xmlns="http://www.mesa.org/xml/B2MML"><ID>P</ID>'
			"<PersonnelClass><ID>Welder</ID></PersonnelClass></PersonnelInformation>"
		)
		result = api.import_b2mml(text)
		self.assertTrue(any("foames_b2mml_import" in w for w in result["warnings"]))

	def test_a_failing_hook_is_reported_and_its_writes_undone(self):
		text = (
			'<MaterialInformation xmlns="http://www.mesa.org/xml/B2MML"><ID>M</ID>'
			"<MaterialDefinition><ID>BRACKET-A</ID></MaterialDefinition></MaterialInformation>"
		)
		TAKEN.clear()
		hooks = [f"{__name__}.failing_hook", f"{__name__}.take_material"]
		with extra_hooks(foames_b2mml_import=hooks):
			result = api.import_b2mml(text, apply=1)
		failed, taken = result["hooks"][0], result["hooks"][1]
		self.assertIn("ERP unreachable", failed["error"])
		self.assertFalse(frappe.db.exists("ToDo", {"description": "b2mml failing hook wrote this"}))
		self.assertEqual(taken["result"], {"definitions": 1})
		self.assertEqual(TAKEN, [(1, True)])

	def test_bad_documents_are_refused(self):
		with self.assertRaises(frappe.ValidationError):
			api.import_b2mml("<not-b2mml/>")
