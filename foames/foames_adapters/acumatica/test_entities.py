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

import unittest

from foames.foames_adapters.acumatica.entities import (
	DEFAULT_ENTITIES,
	EntitySpec,
	parse_external_id,
	pick_child,
	record_label,
	spec_from_override,
)
from foames.foames_adapters.acumatica.fake import field
from foames.foames_adapters.acumatica.rest import unwrap


class TestDefaults(unittest.TestCase):
	def test_defaults_cover_the_defensible_types(self):
		self.assertEqual(DEFAULT_ENTITIES["Item"].entity, "StockItem")
		self.assertEqual(DEFAULT_ENTITIES["Location"].entity, "Warehouse")
		self.assertEqual(DEFAULT_ENTITIES["Workstation"].endpoint, "Manufacturing")
		self.assertEqual(DEFAULT_ENTITIES["Work Order"].entity, "ProductionOrder")
		job = DEFAULT_ENTITIES["Job Card"]
		self.assertEqual(
			(job.entity, job.child_expand, job.child_key),
			("ProductionOrderDetail", "Operations", "OperationNbr"),
		)

	def test_unmapped_types_are_absent(self):
		for reference_type in ("Bill of Materials", "Routing", "Batch", "Asset"):
			self.assertNotIn(reference_type, DEFAULT_ENTITIES)


class TestParse(unittest.TestCase):
	def test_single_key(self):
		keys, child = parse_external_id(DEFAULT_ENTITIES["Item"], "ST-1")
		self.assertEqual((keys, child), (("ST-1",), ""))

	def test_composite_job_card(self):
		keys, child = parse_external_id(DEFAULT_ENTITIES["Job Card"], "AM000037|0010")
		self.assertEqual((keys, child), (("AM000037",), "0010"))

	def test_wrong_part_count_rejected(self):
		with self.assertRaises(ValueError):
			parse_external_id(DEFAULT_ENTITIES["Item"], "A|B")
		with self.assertRaises(ValueError):
			parse_external_id(DEFAULT_ENTITIES["Job Card"], "AM000037")

	def test_filter_quotes_keys(self):
		spec = DEFAULT_ENTITIES["Item"]
		keys, _ = parse_external_id(spec, "O'Brien")
		self.assertEqual(spec.filter_for(keys), "InventoryID eq 'O''Brien'")

	def test_extra_filter_is_anded(self):
		spec = EntitySpec(entity="X", key_fields=("ID",), extra_filter="Status eq 'Open'")
		self.assertEqual(spec.filter_for(("1",)), "ID eq '1' and (Status eq 'Open')")


class TestOverrides(unittest.TestCase):
	def test_spec_from_override(self):
		spec = spec_from_override(
			{
				"entity": "PurchaseOrder",
				"endpoint": "Default",
				"key_fields": "OrderType, OrderNbr",
				"label_fields": "Description, OrderNbr",
				"expand": "Details",
				"extra_filter": "Status eq 'Open'",
			}
		)
		self.assertEqual(spec.entity, "PurchaseOrder")
		self.assertEqual(spec.key_fields, ("OrderType", "OrderNbr"))
		self.assertEqual(spec.expand, "Details")

	def test_override_requires_entity_and_keys(self):
		with self.assertRaises(ValueError):
			spec_from_override({"entity": "", "key_fields": "ID"})
		with self.assertRaises(ValueError):
			spec_from_override({"entity": "X", "key_fields": ""})


class TestRecord(unittest.TestCase):
	def test_label_prefers_label_fields(self):
		spec = DEFAULT_ENTITIES["Item"]
		record = {"InventoryCD": field("WIDGET"), "Description": field("A widget")}
		self.assertEqual(record_label(record, spec), "WIDGET")

	def test_label_falls_back_to_keys(self):
		record = {"InventoryID": field("ST-1")}
		self.assertEqual(record_label(record, DEFAULT_ENTITIES["Item"]), "ST-1")

	def test_pick_child_matches_operation_nbr(self):
		spec = DEFAULT_ENTITIES["Job Card"]
		record = {
			"Operations": [
				{"OperationNbr": field("0010"), "WorkCenter": field("WC1")},
				{"OperationNbr": field("0020"), "WorkCenter": field("WC2")},
			]
		}
		child = pick_child(record, spec, "0020")
		self.assertEqual(unwrap(child["WorkCenter"]), "WC2")
		self.assertIsNone(pick_child(record, spec, "0099"))


if __name__ == "__main__":
	unittest.main()
