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

"""Entity specs and graph-record extraction. No Edge node needed."""

import unittest

from foames.foames_adapters.deltav_edge.entities import (
	DEFAULT_ENTITIES,
	EntitySpec,
	entity_id,
	entity_kind,
	entity_label,
	entity_path,
	entity_record,
	normalize_kind,
	spec_from_override,
)


class TestSpecs(unittest.TestCase):
	def test_kinds_match_ignoring_case_and_punctuation(self):
		spec = EntitySpec(kinds=("Equipment Module", "Unit Module"))
		for spelling in ("Equipment Module", "equipmentmodule", "EQUIPMENT-MODULE", "Equipment_Module"):
			self.assertTrue(spec.accepts(spelling), spelling)
		self.assertFalse(spec.accepts("Control Module"))

	def test_empty_kinds_accept_anything_but_not_nothing(self):
		spec = EntitySpec()
		self.assertTrue(spec.accepts("Control Module"))
		self.assertFalse(spec.accepts(None))
		kinds = EntitySpec(kinds=("Area",))
		self.assertFalse(kinds.accepts(None))
		self.assertFalse(kinds.accepts(""))

	def test_defaults_cover_the_defensible_mappings(self):
		self.assertIn("Asset", DEFAULT_ENTITIES)
		self.assertIn("Location", DEFAULT_ENTITIES)
		self.assertIn("Workstation", DEFAULT_ENTITIES)
		# A DeltaV "Operation" is a batch procedural step, not a routing operation: no default.
		self.assertNotIn("Operation", DEFAULT_ENTITIES)

	def test_spec_from_override(self):
		spec = spec_from_override({"entity_kinds": " Control Module , Area ", "label_field": "displayName"})
		self.assertEqual(spec.kinds, ("Control Module", "Area"))
		self.assertEqual(spec.label_field, "displayName")
		spec = spec_from_override({})
		self.assertEqual(spec.kinds, ())
		self.assertEqual(spec.label_field, "name")


class TestRecordExtraction(unittest.TestCase):
	def test_flat_record(self):
		record = {"id": "1", "type": "Control Module", "name": "PID-101"}
		self.assertIs(entity_record(record), record)
		self.assertEqual(entity_kind(record), "Control Module")
		self.assertEqual(entity_label(record), "PID-101")
		self.assertEqual(entity_id(record), "1")

	def test_nested_and_list_answers(self):
		data = {"result": [{"entity": {"entityType": "Area", "displayName": "North"}}]}
		record = entity_record(data)
		self.assertIsNotNone(record)
		self.assertEqual(entity_kind(record), "Area")
		self.assertEqual(entity_label(record), "North")

	def test_label_falls_back_to_id_then_path(self):
		record = {"entityId": "777", "path": "SYS/AREA"}
		self.assertEqual(entity_label(record, fallback="fb"), "777")
		self.assertEqual(entity_label({"path": "SYS/ONLY"}, fallback="fb"), "SYS/ONLY")
		self.assertEqual(entity_label(None, fallback="fb"), "fb")

	def test_label_field_wins(self):
		record = {"name": "short", "longDescription": "the long one"}
		self.assertEqual(entity_label(record, label_field="longDescription"), "the long one")

	def test_empty_answer(self):
		self.assertIsNone(entity_record(None))
		self.assertIsNone(entity_record({"unrelated": "data"}))
		self.assertIsNone(entity_record([]))

	def test_normalize_kind(self):
		self.assertEqual(normalize_kind("Control Module"), "controlmodule")
		self.assertEqual(normalize_kind(""), "")


if __name__ == "__main__":
	unittest.main()
