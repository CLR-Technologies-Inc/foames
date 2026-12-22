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

import json
import unittest
from datetime import datetime, timedelta, timezone

from foames.foames_process_mining.eventlog import Event, EventLog
from foames.foames_process_mining.isa95 import (
	ISA95_OBJECT_MODELS,
	OBJECT_TYPE_MAP,
	isa95_object_type,
	object_model_table,
	to_isa95,
)
from foames.foames_process_mining.ocel import from_ocel, to_ocel
from foames.foames_process_mining.xes import from_xes, to_xes

T0 = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)


def sample_log() -> EventLog:
	return EventLog(
		[
			Event(
				"WO-1",
				"Start",
				T0,
				"Press-1",
				objects={"machine": ["Press-1"], "work_order": ["WO-1"], "lot": ["L1"]},
			),
			Event(
				"WO-1",
				"Fill",
				T0 + timedelta(minutes=5),
				"Press-1",
				attributes={"count": 40},
				objects={"machine": ["Press-1"], "unit": ["Press-1", "Tank-2"], "operator": ["op-7"]},
			),
			Event("WO-1", "Down", T0 + timedelta(minutes=9), objects={"downtime": ["DT-3"]}),
		],
		name="press log",
	)


class TestObjectTypeMap(unittest.TestCase):
	def test_core_foames_types_map_to_part_2_models(self):
		self.assertEqual(isa95_object_type("machine"), "Equipment")
		self.assertEqual(isa95_object_type("lot"), "MaterialLot")
		self.assertEqual(isa95_object_type("item"), "MaterialDefinition")
		self.assertEqual(isa95_object_type("operator"), "Person")
		self.assertEqual(isa95_object_type("work_order"), "OperationsRequest")
		self.assertEqual(isa95_object_type("job_card"), "SegmentRequirement")
		self.assertEqual(isa95_object_type("recipe"), "OperationsDefinition")

	def test_names_are_normalised(self):
		self.assertEqual(isa95_object_type("Work Order"), "OperationsRequest")
		self.assertEqual(isa95_object_type("work-order"), "OperationsRequest")

	def test_unknown_type_passes_through(self):
		self.assertEqual(isa95_object_type("downtime"), "downtime")

	def test_extra_mapping_wins(self):
		self.assertEqual(isa95_object_type("Downtime", {"downtime": "OperationsEvent"}), "OperationsEvent")
		self.assertEqual(isa95_object_type("machine", {"machine": "PhysicalAsset"}), "PhysicalAsset")

	def test_extra_keys_are_normalised_like_object_types(self):
		self.assertEqual(
			isa95_object_type("Tool Change", {"Tool Change": "OperationsEvent"}), "OperationsEvent"
		)
		self.assertEqual(
			isa95_object_type("tool_change", {"tool-change": "OperationsEvent"}), "OperationsEvent"
		)

	def test_every_alias_belongs_to_one_model(self):
		aliases = [a for _clause, names in ISA95_OBJECT_MODELS.values() for a in names]
		self.assertEqual(len(aliases), len(set(aliases)))
		self.assertEqual(len(OBJECT_TYPE_MAP), len(aliases))

	def test_table_carries_clauses(self):
		table = {row["model"]: row for row in object_model_table()}
		self.assertEqual(table["Equipment"]["clause"], "5.5")
		self.assertEqual(table["OperationsRequest"]["clause"], "6.2.3")
		self.assertIn("machine", table["Equipment"]["foames"])


class TestToIsa95(unittest.TestCase):
	def test_renames_and_merges_objects(self):
		log = to_isa95(sample_log())
		start, fill, down = log.events
		self.assertEqual(
			start.objects,
			{"Equipment": ["Press-1"], "OperationsRequest": ["WO-1"], "MaterialLot": ["L1"]},
		)
		# machine and unit both become Equipment; the shared id appears once.
		self.assertEqual(fill.objects, {"Equipment": ["Press-1", "Tank-2"], "Person": ["op-7"]})
		self.assertEqual(down.objects, {"downtime": ["DT-3"]})

	def test_keeps_everything_else(self):
		original = sample_log()
		log = to_isa95(original)
		self.assertEqual(log.name, "press log")
		self.assertEqual(log.attributes["foames:object_vocabulary"], "isa95")
		self.assertEqual([e.activity for e in log], [e.activity for e in original])
		self.assertEqual(log.events[1].attributes, {"count": 40})
		self.assertEqual(log.case_ids(), ["WO-1"])

	def test_source_log_is_untouched(self):
		original = sample_log()
		to_isa95(original)
		self.assertIn("machine", original.events[0].objects)
		self.assertNotIn("foames:object_vocabulary", original.attributes)

	def test_ocel_object_types_use_isa95_names(self):
		data = to_ocel(to_isa95(sample_log()))
		types = {t["name"] for t in data["objectTypes"]}
		self.assertTrue({"Equipment", "MaterialLot", "OperationsRequest", "Person"} <= types)
		self.assertNotIn("machine", types)
		back = from_ocel(json.dumps(data))
		self.assertEqual(back.events[1].objects["Equipment"], ["Press-1", "Tank-2"])

	def test_ocel_round_trip_keeps_ids_that_start_with_a_model_name(self):
		log = EventLog(
			[Event("WO-1", "Fill", T0, objects={"lot": ["MaterialLot:L1"], "work_order": ["WO-1"]})]
		)
		back = from_ocel(to_ocel(to_isa95(log))).events[0]
		self.assertEqual(back.objects["MaterialLot"], ["MaterialLot:L1"])
		self.assertEqual(back.objects["OperationsRequest"], ["WO-1"])

	def test_ocel_keeps_a_prefixed_id_when_its_tail_is_another_object(self):
		log = EventLog([Event("L1", "Fill", T0, objects={"lot": ["MaterialLot:L1"]})])
		back = from_ocel(to_ocel(to_isa95(log))).events[0]
		self.assertEqual((back.case_id, back.objects["MaterialLot"]), ("L1", ["MaterialLot:L1"]))

	def test_ocel_ids_stay_distinct_when_a_qualified_id_is_already_taken(self):
		log = EventLog(
			[
				Event(
					"Equipment:X",
					"Fill",
					T0,
					objects={"lot": ["X"], "machine": ["X"], "unit": ["Equipment:X"]},
				)
			]
		)
		data = to_ocel(to_isa95(log))
		ids = [o["id"] for o in data["objects"]]
		self.assertEqual(len(ids), len(set(ids)))
		self.assertEqual(len(ids), 4)
		back = from_ocel(data).events[0]
		self.assertEqual(back.case_id, "Equipment:X")
		self.assertEqual(back.objects["MaterialLot"], ["X"])
		self.assertEqual(sorted(back.objects["Equipment"]), ["Equipment:X", "X"])

	def test_xes_carries_the_vocabulary_marker(self):
		self.assertIn("foames:object_vocabulary", to_xes(to_isa95(sample_log())))

	def test_xes_round_trip_keeps_isa95_objects(self):
		text = to_xes(to_isa95(sample_log()))
		self.assertIn('key="foames:object:Equipment"', text)
		self.assertIn('key="foames:object_vocabulary" value="isa95"', text)
		back = from_xes(text)
		self.assertEqual(back.events[0].objects["OperationsRequest"], ["WO-1"])

	def test_isa88_batch_events_read_as_isa95_objects(self):
		from foames.foames_mes import isa88

		start = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
		events = isa88.batch_events(
			[
				isa88.PhaseObservation("B-1", "Charge", "Running", start, unit="R-101", recipe="Recipe-A"),
				isa88.PhaseObservation(
					"B-1", "Charge", "Complete", start + timedelta(minutes=5), unit="R-101", recipe="Recipe-A"
				),
			]
		)
		log = to_isa95(EventLog(events))
		self.assertEqual(
			log.events[0].objects,
			{"MaterialLot": ["B-1"], "Equipment": ["R-101"], "OperationsDefinition": ["Recipe-A"]},
		)


if __name__ == "__main__":
	unittest.main()
