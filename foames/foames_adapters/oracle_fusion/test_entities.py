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

from foames.foames_adapters.oracle_fusion.entities import (
	DEFAULT_ENTITIES,
	EntitySpec,
	parse_external_id,
	record_label,
	spec_from_override,
)


class TestDefaults(unittest.TestCase):
	def test_defaults_cover_the_defensible_types(self):
		item = DEFAULT_ENTITIES["Item"]
		self.assertEqual(item.entity, "itemsV2")
		self.assertEqual(item.key_fields, ("OrganizationCode", "ItemNumber"))
		work_order = DEFAULT_ENTITIES["Work Order"]
		self.assertEqual(work_order.entity, "workOrders")
		self.assertEqual(work_order.key_fields, ("OrganizationCode", "WorkOrderNumber"))
		job = DEFAULT_ENTITIES["Job Card"]
		self.assertEqual(job.entity, "WorkOrderOperation")
		self.assertEqual(job.key_fields, ("OperationSequenceNumber",))
		self.assertEqual(job.parent_entity, "workOrders")
		self.assertEqual(job.parent_key_fields, ("OrganizationCode", "WorkOrderNumber"))
		self.assertEqual(job.parent_id_field, "WorkOrderId")
		self.assertEqual(job.id_part_count, 3)

	def test_unmapped_types_are_absent(self):
		for reference_type in ("Bill of Materials", "Routing", "Batch", "Asset", "Location"):
			self.assertNotIn(reference_type, DEFAULT_ENTITIES)


class TestParse(unittest.TestCase):
	def test_item_key_is_organization_and_number(self):
		self.assertEqual(parse_external_id(DEFAULT_ENTITIES["Item"], "M1|MTS-1"), ("M1", "MTS-1"))

	def test_composite_job_card(self):
		self.assertEqual(
			parse_external_id(DEFAULT_ENTITIES["Job Card"], "M1|WO-1|10"), ("M1", "WO-1", "10")
		)

	def test_job_card_parent_and_child_queries(self):
		spec = DEFAULT_ENTITIES["Job Card"]
		self.assertEqual(
			spec.parent_query_for(("M1", "WO-1")),
			'OrganizationCode="M1" and WorkOrderNumber="WO-1"',
		)
		self.assertEqual(spec.query_for(("10",)), 'OperationSequenceNumber="10"')
		self.assertEqual(spec.child_path("1001"), "workOrders/1001/child/WorkOrderOperation")

	def test_wrong_part_count_rejected(self):
		with self.assertRaises(ValueError):
			parse_external_id(DEFAULT_ENTITIES["Item"], "MTS-1")
		with self.assertRaises(ValueError):
			parse_external_id(DEFAULT_ENTITIES["Item"], "M1|MTS-1|X")
		with self.assertRaises(ValueError):
			parse_external_id(DEFAULT_ENTITIES["Job Card"], "WO-1")
		with self.assertRaises(ValueError):
			parse_external_id(DEFAULT_ENTITIES["Job Card"], "WO-1|10")

	def test_query_quotes_keys(self):
		spec = EntitySpec(entity="X", key_fields=("ID",))
		keys = parse_external_id(spec, 'A"B')
		self.assertEqual(spec.query_for(keys), 'ID="A\\"B"')

	def test_extra_q_is_anded(self):
		spec = EntitySpec(entity="X", key_fields=("ID",), extra_q='Status="Open"')
		self.assertEqual(spec.query_for(("1",)), 'ID="1" and (Status="Open")')


class TestOverrides(unittest.TestCase):
	def test_spec_from_override(self):
		spec = spec_from_override(
			{
				"entity": "purchaseOrders",
				"key_fields": "OrderNumber, LineNumber",
				"label_fields": "Supplier, OrderNumber",
				"extra_q": 'Status="Approved"',
			}
		)
		self.assertEqual(spec.entity, "purchaseOrders")
		self.assertEqual(spec.key_fields, ("OrderNumber", "LineNumber"))

	def test_override_requires_entity_and_keys(self):
		with self.assertRaises(ValueError):
			spec_from_override({"entity": "", "key_fields": "ID"})
		with self.assertRaises(ValueError):
			spec_from_override({"entity": "X", "key_fields": ""})

	def test_child_spec_from_override(self):
		spec = spec_from_override(
			{
				"entity": "WorkOrderOperation",
				"key_fields": "OperationSequenceNumber",
				"parent_entity": "workOrders",
				"parent_key_fields": "OrganizationCode, WorkOrderNumber",
				"parent_id_field": "WorkOrderId",
			}
		)
		self.assertEqual(spec.id_part_count, 3)
		self.assertEqual(spec.child_path("7"), "workOrders/7/child/WorkOrderOperation")

	def test_parent_fields_need_a_parent_entity(self):
		with self.assertRaises(ValueError):
			spec_from_override({"entity": "X", "key_fields": "ID", "parent_id_field": "ParentId"})
		with self.assertRaises(ValueError):
			spec_from_override(
				{"entity": "X", "key_fields": "ID", "parent_entity": "parents"}
			)


class TestRecord(unittest.TestCase):
	def test_label_prefers_label_fields(self):
		spec = DEFAULT_ENTITIES["Item"]
		record = {"Description": "A bolt", "ItemNumber": "MTS-1"}
		self.assertEqual(record_label(record, spec), "A bolt")

	def test_label_falls_back_to_keys(self):
		record = {"ItemNumber": "MTS-1"}
		self.assertEqual(record_label(record, DEFAULT_ENTITIES["Item"]), "MTS-1")


if __name__ == "__main__":
	unittest.main()
