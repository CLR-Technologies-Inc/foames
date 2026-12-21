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


"""Pure tests for the ISA-95 model, the B2MML reader and writer and the FoaMES field mapping."""

import os
import unittest
from datetime import datetime, timedelta, timezone

from foames.foames_adapters.b2mml import b2mml, mapping
from foames.foames_adapters.b2mml import isa95 as m

DATA = os.path.join(os.path.dirname(__file__), "test_data")
UTC = timezone.utc
CET = timezone(timedelta(hours=1))
PUBLISHED = datetime(2026, 12, 21, 6, 0, tzinfo=UTC)


def data(name):
	with open(os.path.join(DATA, name), "rb") as handle:
		return handle.read()


def full_document():
	return m.Isa95Document(
		equipment=[
			m.Equipment(
				"LINE-2",
				"Line 2",
				"ProductionLine",
				children=[
					m.Equipment(
						"LASER-1",
						"Fibre laser",
						"WorkCell",
						class_ids=["Laser"],
						physical_asset_id="FA-77",
						properties=[
							m.Property("SerialNumber", "SN-1"),
							m.Property("IdealCycleTime", "12.5", "s", "double"),
						],
					)
				],
			)
		],
		equipment_classes=[m.EquipmentClass("Laser", level="WorkCell")],
		material_classes=[m.MaterialClass("MHP-1", "Dry", [m.Property("Atmosphere", "Dry room")])],
		material_definitions=[m.MaterialDefinition("BRACKET-A", "Bracket", ["MHP-1"])],
		material_lots=[
			m.MaterialLot(
				"B-9",
				"BRACKET-A",
				status="Waiting",
				storage_location="Q-LASER",
				quantity=m.Quantity(12.0, "ea"),
			)
		],
		personnel_classes=[m.PersonnelClass("FoaMES Operator")],
		persons=[m.Person("op@example.com", "Op One", ["FoaMES Operator"])],
		process_segments=[
			m.ProcessSegment(
				"CTS-00001",
				"Cut bracket",
				parameters=[m.Property("CycleTime", "40", "s", "double")],
				specs=[
					m.ResourceSpec(
						"material",
						"Output",
						object_ids=["BRACKET-A"],
						use="Produced",
						quantity=m.Quantity(2.0),
					),
					m.ResourceSpec("equipment", "Machine", object_ids=["LASER-1"], quantity=m.Quantity(1.0)),
					m.ResourceSpec(
						"personnel",
						"Operator",
						class_ids=["FoaMES Operator"],
						quantity=m.Quantity(0.5, "person"),
					),
				],
			)
		],
		schedules=[
			m.OperationsSchedule(
				"PSCH-1",
				"Week 52",
				start="2026-12-21T06:00:00+00:00",
				requests=[
					m.OperationsRequest(
						"WO-1",
						priority=2,
						segments=[
							m.SegmentRequirement(
								"WO-1/10/CUT",
								process_segment_id="CUT",
								earliest_start="2026-12-21T06:00:00+00:00",
								latest_end="2026-12-21T09:00:00+00:00",
								duration_seconds=5400,
								requirements=[
									m.ResourceSpec("equipment", object_ids=["LASER-1"], class_ids=["Laser"])
								],
							)
						],
					)
				],
			)
		],
	)


class TestDurations(unittest.TestCase):
	def test_round_trip_and_forms(self):
		self.assertEqual(m.duration_iso(90), "PT90S")
		self.assertEqual(m.duration_iso(1.5), "PT1.5S")
		self.assertEqual(m.duration_iso(None), "")
		self.assertEqual(m.duration_seconds("PT2H30M"), 9000)
		self.assertEqual(m.duration_seconds("P1DT1S"), 86401)
		self.assertEqual(m.duration_seconds("PT1.5H"), 5400)
		self.assertEqual(m.duration_seconds("P1W"), 604800)
		self.assertIsNone(m.duration_seconds(""))

	def test_refuses_calendar_units_and_garbage(self):
		for text in ("P1M", "P1Y", "PT", "P", "90", "PT5X", "PT5"):
			with self.subTest(text=text), self.assertRaises(ValueError):
				m.duration_seconds(text)


class TestMappingTable(unittest.TestCase):
	def test_every_row_names_a_clause_of_part_2(self):
		models = {row["model"] for row in m.MAPPING}
		self.assertEqual(
			models,
			{
				"Personnel",
				"Role-based equipment",
				"Physical asset",
				"Material",
				"Process segment",
				"Operations schedule",
			},
		)
		clauses = {"5.4", "5.5", "5.6", "5.7", "5.8", "6.2", "6.2.3", "6.2.4"}
		for row in m.MAPPING:
			self.assertIn(row["clause"], clauses, row)
			self.assertTrue(row["foames"] and row["direction"], row)


class TestWriter(unittest.TestCase):
	def test_every_information_type_round_trips(self):
		doc = full_document()
		for information in b2mml.INFORMATION_TYPES:
			with self.subTest(information=information):
				text = b2mml.to_b2mml(doc, information, published=PUBLISHED)
				back = b2mml.parse(text)
				self.assertIn(b2mml.NAMESPACE, text)
				if information == "equipment":
					self.assertEqual(back.equipment, doc.equipment)
					self.assertEqual(back.equipment_classes, doc.equipment_classes)
				elif information == "material":
					self.assertEqual(back.material_classes, doc.material_classes)
					self.assertEqual(back.material_definitions, doc.material_definitions)
					self.assertEqual(back.material_lots, doc.material_lots)
				elif information == "personnel":
					self.assertEqual(back.persons, doc.persons)
					self.assertEqual(back.personnel_classes, doc.personnel_classes)
				elif information == "process_segment":
					segment = back.process_segments[0]
					# Written in schema order: personnel, equipment, material specifications.
					self.assertEqual([s.kind for s in segment.specs], ["personnel", "equipment", "material"])
					self.assertEqual(segment.parameters, doc.process_segments[0].parameters)
				else:
					request = back.schedules[0].requests[0]
					self.assertEqual(back.schedules[0].id, "PSCH-1")
					self.assertEqual(request.priority, 2)
					self.assertEqual(request.segments[0].duration_seconds, 5400)
					self.assertEqual(request.segments[0].requirements[0].object_ids, ["LASER-1"])

	def test_transaction_envelope_and_bare_element(self):
		doc = full_document()
		wrapped = b2mml.to_b2mml(doc, "equipment", verb="Process", published=PUBLISHED)
		self.assertIn("<ProcessEquipmentInformation", wrapped)
		self.assertIn('releaseID="7.01"', wrapped)
		self.assertIn("<Process />", wrapped)
		self.assertIn("<CreationDateTime>2026-12-21T06:00:00+00:00</CreationDateTime>", wrapped)
		bare = b2mml.to_b2mml(doc, "equipment", verb=None, published=PUBLISHED)
		self.assertTrue(bare.split("\n", 1)[1].startswith("<EquipmentInformation"))

	def test_equipment_children_follow_schema_order(self):
		text = b2mml.to_b2mml(full_document(), "equipment", verb=None, published=PUBLISHED)
		laser = text[text.index("<ID>LASER-1</ID>") :]
		order = [
			laser.index(tag)
			for tag in ("<EquipmentLevel>", "<PhysicalAssetID>", "<EquipmentProperty>", "<EquipmentClassID>")
		]
		self.assertEqual(order, sorted(order))

	def test_storage_location_travels_as_a_lot_property(self):
		text = b2mml.to_b2mml(full_document(), "material", verb=None, published=PUBLISHED)
		self.assertNotIn("<StorageLocation>", text)
		self.assertIn("<ID>StorageLocation</ID>", text)

	def test_refuses_unknown_information_or_verb(self):
		with self.assertRaises(ValueError):
			b2mml.to_b2mml(full_document(), "orders")
		with self.assertRaises(ValueError):
			b2mml.to_b2mml(full_document(), "equipment", verb="Delete")


class TestReader(unittest.TestCase):
	def test_reads_an_older_release_transaction(self):
		doc = b2mml.parse(data("operations_schedule_v0600.xml"))
		self.assertEqual(doc.counts()["operations_requests"], 2)
		self.assertEqual(doc.counts()["segment_requirements"], 3)
		first = doc.schedules[0].requests[0]
		self.assertEqual((first.id, first.priority), ("WO-1001", 3))
		self.assertEqual(first.segments[0].duration_seconds, 9000)
		self.assertEqual(first.segments[0].requirements[0].object_ids, ["LASER-1", "LASER-9"])
		self.assertEqual(first.segments[1].requirements[0].quantity, m.Quantity(480.0, "ea"))

	def test_reads_the_wbf_namespace_and_nested_hierarchy(self):
		doc = b2mml.parse(data("equipment_v0401.xml"))
		ids = [e.id for top in doc.equipment for e, _parent in top.walk()]
		self.assertEqual(ids, ["SITE-A", "AREA-FAB", "LINE-2", "LASER-1", "CONTROL-1"])

	def test_refuses_what_it_cannot_read(self):
		cases = {
			"empty": b"",
			"not xml": b"<EquipmentInformation>",
			"other namespace": b'<EquipmentInformation xmlns="urn:other"><ID>x</ID></EquipmentInformation>',
			"no data area": b'<SyncEquipment xmlns="http://www.mesa.org/xml/B2MML"/>',
			"no id": b'<Equipment xmlns="http://www.mesa.org/xml/B2MML"><Description>x</Description></Equipment>',
			"entity": b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><Equipment><ID>&a;</ID></Equipment>',
			"bad duration": b'<OperationsRequest xmlns="http://www.mesa.org/xml/B2MML"><ID>W</ID><SegmentRequirement><ID>S</ID><Duration>P1M</Duration></SegmentRequirement></OperationsRequest>',
		}
		for label, text in cases.items():
			with self.subTest(label), self.assertRaises(b2mml.B2MMLError):
				b2mml.parse(text)

	def test_refuses_oversized_documents(self):
		with self.assertRaises(b2mml.B2MMLError):
			b2mml.parse(b" " * (b2mml.MAX_BYTES + 1))

	def test_flattens_nested_segment_requirements(self):
		text = b"""<OperationsRequest xmlns="http://www.mesa.org/xml/B2MML"><ID>W</ID>
		<SegmentRequirement><ID>S1</ID><SegmentRequirement><ID>S1.1</ID></SegmentRequirement></SegmentRequirement>
		</OperationsRequest>"""
		doc = b2mml.parse(text)
		self.assertEqual([s.id for s in doc.schedules[0].requests[0].segments], ["S1", "S1.1"])


class TestExportMapping(unittest.TestCase):
	def test_machines_group_under_lines_and_keep_out_empty_values(self):
		doc = mapping.equipment_from_machines(
			[
				{
					"name": "M2",
					"title": "Press",
					"line": "L1",
					"machine_type": "Press",
					"ideal_cycle_seconds": 0,
					"ecl": "3",
				},
				{
					"name": "M1",
					"title": "Lathe",
					"line": "",
					"machine_type": "",
					"asset_reference": "ER-1",
					"serial_number": "S1",
				},
			],
			{"ER-1": "ASSET-001"},
		)
		self.assertEqual([e.id for e in doc.equipment], ["L1", "M1"])
		self.assertEqual(doc.equipment[0].level, "ProductionLine")
		press = doc.equipment[0].children[0]
		self.assertEqual(press.class_ids, ["Press"])
		self.assertEqual([p.id for p in press.properties], ["EquipmentComplexityLevel"])
		self.assertEqual(doc.equipment[1].physical_asset_id, "ASSET-001")
		self.assertEqual([c.id for c in doc.equipment_classes], ["Press"])

	def test_material_lots_sum_open_entries_per_batch(self):
		doc = mapping.material_from_site(
			profiles=[
				{"name": "MHP-1", "title": "Dry", "item": "RESIN", "atmosphere": "Dry room", "mpc_level": 3}
			],
			items=[{"external_id": "RESIN", "label": "Resin"}],
			queue_entries=[
				{
					"item": "RESIN",
					"batch": "B1",
					"quantity": 2,
					"uom": "kg",
					"status": "Waiting",
					"queue": "Q1",
				},
				{
					"item": "RESIN",
					"batch": "B1",
					"quantity": 3,
					"uom": "kg",
					"status": "In Process",
					"queue": "Q1",
				},
				{"item": "RESIN", "batch": "B2", "quantity": 9, "uom": "kg", "status": "Done", "queue": "Q1"},
				{"item": "CAP", "batch": "", "quantity": 1, "status": "Waiting"},
			],
			bins=[{"item": "SCREW"}],
		)
		self.assertEqual([d.id for d in doc.material_definitions], ["RESIN", "CAP", "SCREW"])
		self.assertEqual(doc.material_definitions[0].class_ids, ["MHP-1"])
		self.assertEqual(len(doc.material_lots), 1)
		self.assertEqual(doc.material_lots[0].quantity, m.Quantity(5.0, "kg"))

	def test_process_segment_leaves_rates_out(self):
		doc = mapping.process_segments_from_standards(
			[
				{
					"name": "CTS-1",
					"title": "Cut",
					"machine": "M1",
					"item_reference": "ER-9",
					"cycle_seconds": 40.0,
					"manual_seconds": 10.0,
					"machines_per_operator": 2.0,
					"parts_per_cycle": 2.0,
					"labor_rate": 99.0,
					"machine_rate": 77.0,
				}
			],
			{"ER-9": "BRACKET-A"},
		)
		segment = doc.process_segments[0]
		ids = [p.id for p in segment.parameters]
		self.assertIn("CycleTime", ids)
		self.assertFalse(any("rate" in i.lower() for i in ids))
		self.assertEqual([s.kind for s in segment.specs], ["personnel", "equipment", "material"])
		self.assertEqual(segment.specs[0].quantity, m.Quantity(0.5, "person"))

	def test_schedule_uses_placed_operations_when_present(self):
		doc = mapping.schedule_from_site(
			{"name": "PSCH-1", "title": "W52", "schedule_start": datetime(2026, 12, 21, 6)},
			[
				{
					"job": "WO-1",
					"operation": "CUT",
					"sequence": 10,
					"machines": "M1, M2",
					"setup_minutes": 10,
					"run_minutes": 50,
					"release_date": datetime(2026, 12, 21, 6),
					"due_date": datetime(2026, 12, 22, 18),
					"quantity": 5,
					"priority": 1,
				},
				{
					"job": "WO-1",
					"operation": "BEND",
					"sequence": 20,
					"machine_type": "Brake",
					"due_date": datetime(2026, 12, 23, 18),
				},
			],
			[
				{
					"job": "WO-1",
					"operation": "CUT",
					"sequence": 10,
					"machine": "M2",
					"start_time": datetime(2026, 12, 21, 7),
					"end_time": datetime(2026, 12, 21, 8),
					"status": "Scheduled",
				}
			],
			CET,
		)
		request = doc.schedules[0].requests[0]
		cut, bend = request.segments
		self.assertEqual(cut.requirements[0].object_ids, ["M2"])
		self.assertEqual(cut.earliest_start, "2026-12-21T07:00:00+01:00")
		self.assertEqual(cut.duration_seconds, 3600)
		self.assertEqual(cut.state, "Scheduled")
		self.assertEqual(bend.requirements[0].class_ids, ["Brake"])
		self.assertEqual(request.end, "2026-12-23T18:00:00+01:00")
		self.assertEqual(request.start, "2026-12-21T06:00:00+01:00")


class TestImportMapping(unittest.TestCase):
	def test_work_units_become_machines_on_their_line(self):
		doc = b2mml.parse(data("equipment_v0401.xml"))
		machines, warnings = mapping.machines_from_equipment(doc)
		self.assertEqual(len(machines), 1)
		laser = machines[0]
		self.assertEqual(laser["code"], "LASER-1")
		self.assertEqual(laser["line"], "LINE-2")
		self.assertEqual(laser["machine_type"], "Laser")
		self.assertEqual(laser["manufacturer"], "Example Lasers")
		self.assertEqual(laser["ideal_cycle_seconds"], 12.5)
		self.assertNotIn("ecl", laser)
		self.assertTrue(any("1 to 5" in w for w in warnings))
		self.assertTrue(any("CONTROL-1" in w for w in warnings))

	def test_schedule_rows_keep_known_machines_and_convert_times(self):
		doc = b2mml.parse(data("operations_schedule_v0600.xml"))
		rows, warnings = mapping.schedule_rows_from(doc, {"LASER-1"}, CET)
		self.assertEqual(
			[(r["job"], r["operation"], r["sequence"]) for r in rows],
			[("WO-1001", "CUT", 10), ("WO-1001", "BEND", 20), ("WO-1002", "WO-1002-10", 10)],
		)
		cut, bend, other = rows[0], rows[1], rows[2]
		self.assertEqual(cut["machines"], "LASER-1")
		self.assertEqual(cut["machine_type"], "Laser")
		self.assertEqual(cut["quantity"], 500)
		self.assertEqual(cut["run_minutes"], 150)
		self.assertEqual(cut["release_date"], datetime(2026, 12, 21, 7, 0))
		self.assertEqual(bend["quantity"], 480)
		self.assertEqual(bend["due_date"], datetime(2026, 12, 22, 18, 0))
		self.assertEqual(other["due_date"], datetime(2026, 12, 24, 13, 0))
		self.assertEqual(other["source"], "B2MML")
		self.assertEqual(warnings, ["WO-1001 / WO-1001-10: unknown machine LASER-9 left out"])

	def test_segment_with_only_unknown_machines_is_held_back(self):
		doc = b2mml.parse(data("operations_schedule_v0600.xml"))
		rows, warnings = mapping.schedule_rows_from(doc, set(), CET)
		self.assertNotIn("CUT", [r["operation"] for r in rows])
		self.assertTrue(any("not imported" in w and "LASER-1, LASER-9" in w for w in warnings))
		# Segments that named no machine stay unrestricted, as in the source.
		self.assertIn("BEND", [r["operation"] for r in rows])

	def test_lot_quantities_add_up_per_unit(self):
		entries = [
			{"item": "RESIN", "batch": "B1", "quantity": 1, "uom": "kg", "status": "Waiting"},
			{"item": "RESIN", "batch": "B1", "quantity": 500, "uom": "g", "status": "Waiting"},
			{"item": "RESIN", "batch": "B1", "quantity": 2, "uom": "kg", "status": "Waiting"},
		]
		doc = mapping.material_from_site([], [], entries, [])
		self.assertEqual(len(doc.material_lots), 1)
		lot = doc.material_lots[0]
		self.assertEqual((lot.quantity.value, lot.quantity.uom), (3.0, "kg"))
		self.assertEqual([(q.value, q.uom) for q in lot.other_quantities], [(500.0, "g")])
		back = b2mml.parse(b2mml.to_b2mml(doc, "material"))
		self.assertEqual([(q.value, q.uom) for q in back.material_lots[0].other_quantities], [(500.0, "g")])

	def test_schedule_export_uses_build_minutes_and_row_dates_when_unplaced(self):
		jobs = [
			{
				"job": "J1",
				"operation": "OP",
				"sequence": 10,
				"quantity": 5,
				"cycle_seconds": 60,
				"release_date": "2026-12-21 08:00:00",
				"due_date": "2026-12-22 08:00:00",
				"machines": "M1",
			},
		]
		unplaced = [{"job": "J1", "operation": "OP", "sequence": 10, "status": "Unscheduled"}]
		doc = mapping.schedule_from_site({"name": "S1"}, jobs, unplaced, CET)
		segment = doc.schedules[0].requests[0].segments[0]
		self.assertEqual(segment.duration_seconds, 300)
		self.assertTrue(segment.earliest_start.startswith("2026-12-21T08:00:00"))
		self.assertEqual(segment.state, "Unscheduled")
		self.assertEqual(segment.requirements[0].object_ids, ["M1"])
		placed = [
			{
				"job": "J1",
				"operation": "OP",
				"sequence": 10,
				"status": "Scheduled",
				"machine": "M2",
				"start_time": "2026-12-21 09:00:00",
				"end_time": "2026-12-21 09:12:00",
				"setup_minutes": 2,
				"run_minutes": 10,
			},
		]
		segment = (
			mapping.schedule_from_site({"name": "S1"}, jobs, placed, CET).schedules[0].requests[0].segments[0]
		)
		self.assertEqual(segment.duration_seconds, 720)
		self.assertEqual(segment.requirements[0].object_ids, ["M2"])

	def test_setup_group_survives_a_round_trip(self):
		jobs = [{"job": "J1", "operation": "OP", "sequence": 10, "quantity": 5, "setup_group": "RED"}]
		doc = mapping.schedule_from_site({"name": "S1"}, jobs, [], CET)
		back = b2mml.parse(b2mml.to_b2mml(doc, "operations_schedule"))
		rows, _warnings = mapping.schedule_rows_from(back, set(), CET)
		self.assertEqual(rows[0]["setup_group"], "RED")

	def test_deep_nesting_is_refused(self):
		depth = b2mml.MAX_DEPTH + 1
		text = (
			'<EquipmentInformation xmlns="http://www.mesa.org/xml/B2MML">'
			+ "<Equipment><ID>E</ID>" * depth
			+ "</Equipment>" * depth
			+ "</EquipmentInformation>"
		)
		with self.assertRaisesRegex(b2mml.B2MMLError, "deeper than"):
			b2mml.parse(text)

	def test_dtd_is_refused(self):
		payload = '<EquipmentInformation xmlns="http://www.mesa.org/xml/B2MML"><Equipment><ID>E1</ID></Equipment></EquipmentInformation>'
		self.assertEqual(b2mml.parse(payload).equipment[0].id, "E1")
		with self.assertRaisesRegex(b2mml.B2MMLError, "Refused XML construct: DTDForbidden"):
			b2mml.parse('<?xml version="1.0"?><!DOCTYPE EquipmentInformation>' + payload)

	def test_site_datetime(self):
		self.assertEqual(mapping.site_datetime("2026-12-21T06:00:00Z", CET), datetime(2026, 12, 21, 7, 0))
		self.assertEqual(mapping.site_datetime("2026-12-21T06:00:00", CET), datetime(2026, 12, 21, 6, 0))
		self.assertIsNone(mapping.site_datetime("", CET))
		with self.assertRaises(ValueError):
			mapping.site_datetime("tomorrow", CET)


if __name__ == "__main__":
	unittest.main()
