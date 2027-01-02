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

from foames.foames_adapters.base import AdapterError, AdapterUnavailable
from foames.foames_adapters.oracle_fusion.adapter import OracleFusionAdapter
from foames.foames_adapters.oracle_fusion.entities import DEFAULT_ENTITIES, spec_from_override
from foames.foames_adapters.oracle_fusion.fake import FakeFusion
from foames.foames_adapters.oracle_fusion.rest import Connection, Response, RestClient


class Settings:
	"""A stand-in for the Oracle Fusion Settings DocType, with injectable rows and transport."""

	def __init__(self, enabled=1, instance_url="https://acme.fa.us2.oraclecloud.com", overrides=None):
		self.enabled = enabled
		self.instance_url = instance_url
		self._overrides = overrides or {}

	def entity_specs(self):
		specs = dict(DEFAULT_ENTITIES)
		for reference_type, row_data in self._overrides.items():
			specs[reference_type] = spec_from_override(row_data)
		return specs

	def client(self, transport=None):
		return RestClient(
			Connection(
				instance_url=self.instance_url,
				auth_method="oauth2",
				client_id="client-id",
				client_secret="shh",
				token_url="https://idcs-xxx.identity.oraclecloud.com/oauth2/v1/token",
			),
			transport=transport,
		)


def resources():
	return {
		"itemsV2": [
			{"OrganizationCode": "M1", "ItemNumber": "MTS-1", "ItemDescription": "A widget"},
			{"OrganizationCode": "M1", "ItemNumber": "MTS-2", "ItemDescription": "A sprocket"},
			{"OrganizationCode": "M2", "ItemNumber": "MTS-1", "ItemDescription": "A gadget"},
		],
		"workOrders": [
			{
				"WorkOrderId": "1001",
				"OrganizationCode": "M1",
				"WorkOrderNumber": "WO-100",
				"Description": "Build widget",
				"WorkOrderStatusCode": "Released",
			}
		],
		"inventoryItems": [
			{"Description": "A widget", "ItemNumber": "MTS-1"},
		],
		"WorkOrderOperation": [
			{
				"WorkOrderOperationId": "2001",
				"WorkOrderId": "1001",
				"OperationSequenceNumber": "10",
				"OperationDescription": "Cut",
			},
			{
				"WorkOrderOperationId": "2002",
				"WorkOrderId": "1001",
				"OperationSequenceNumber": "20",
				"OperationDescription": "Weld",
			},
			{
				"WorkOrderOperationId": "2003",
				"WorkOrderId": "9999",
				"OperationSequenceNumber": "10",
				"OperationDescription": "Other order",
			},
		],
	}


def adapter(fake=None, **settings_kwargs):
	return OracleFusionAdapter(
		settings=Settings(**settings_kwargs), transport=fake or FakeFusion(resources())
	)


class TestAdapter(unittest.TestCase):
	def test_a_shortened_page_with_more_rows_is_still_ambiguous(self):
		# The pod answers one row per page and reports hasMore; the second match must still
		# be seen rather than the first one taken as unique.
		data = resources()
		data["itemsV2"].append({"OrganizationCode": "M1", "ItemNumber": "MTS-1", "ItemDescription": "Twin"})
		with self.assertRaises(AdapterError):
			adapter(FakeFusion(data, page_cap=1)).resolve("Item", "M1|MTS-1")

	def test_a_shortened_page_still_resolves_a_unique_match(self):
		resolved = adapter(FakeFusion(resources(), page_cap=1)).resolve("Item", "M1|MTS-1")
		self.assertEqual(resolved.label, "A widget")

	def test_rejected_credentials_leave_the_reference_unverified(self):
		class Rejecting(FakeFusion):
			@staticmethod
			def _resource(resource, query):
				return Response(403, {}, b'{"title": "Forbidden"}')

		with self.assertRaises(AdapterUnavailable):
			adapter(Rejecting(resources())).resolve("Item", "M1|MTS-1")

	def test_resolves_an_item(self):
		resolved = adapter().resolve("Item", "M1|MTS-1")
		self.assertEqual(resolved.reference_type, "Item")
		self.assertEqual(resolved.external_id, "M1|MTS-1")
		self.assertEqual(resolved.label, "A widget")
		self.assertEqual(resolved.data["record"]["ItemNumber"], "MTS-1")

	def test_item_number_alone_is_not_a_valid_id(self):
		with self.assertRaises(AdapterError):
			adapter().resolve("Item", "MTS-1")

	def test_same_item_number_in_another_organization(self):
		resolved = adapter().resolve("Item", "M2|MTS-1")
		self.assertEqual(resolved.label, "A gadget")

	def test_missing_record_resolves_to_none(self):
		self.assertIsNone(adapter().resolve("Item", "M1|NOPE"))

	def test_work_order_resolves(self):
		resolved = adapter().resolve("Work Order", "M1|WO-100")
		self.assertEqual(resolved.label, "Build widget")
		self.assertEqual(resolved.data["resource"], "workOrders")

	def test_job_card_resolves_an_operation_through_the_parent(self):
		resolved = adapter().resolve("Job Card", "M1|WO-100|20")
		self.assertEqual(resolved.external_id, "M1|WO-100|20")
		self.assertEqual(resolved.label, "Weld")
		self.assertEqual(resolved.data["record"]["OperationDescription"], "Weld")

	def test_job_card_child_path_keeps_operations_apart(self):
		# Operation 10 also exists under a different work order id; the child path
		# under WO-100's WorkOrderId must return only WO-100's row.
		resolved = adapter().resolve("Job Card", "M1|WO-100|10")
		self.assertEqual(resolved.label, "Cut")

	def test_job_card_with_unknown_work_order_resolves_to_none(self):
		self.assertIsNone(adapter().resolve("Job Card", "M1|WO-999|10"))

	def test_job_card_with_unknown_operation_resolves_to_none(self):
		self.assertIsNone(adapter().resolve("Job Card", "M1|WO-100|99"))

	def test_bad_id_shape_is_an_adapter_error(self):
		with self.assertRaises(AdapterError):
			adapter().resolve("Item", "M1|MTS-1|X")
		with self.assertRaises(AdapterError):
			adapter().resolve("Job Card", "WO-100")
		with self.assertRaises(AdapterError):
			adapter().resolve("Job Card", "M1|WO-100|10|extra")

	def test_unavailable_without_instance_url(self):
		self.assertFalse(adapter(instance_url="").is_available())
		self.assertFalse(adapter(enabled=0).is_available())

	def test_unsupported_type_is_rejected(self):
		with self.assertRaises(AdapterError):
			adapter().resolve("Batch", "X")

	def test_site_mapping_overrides_a_default(self):
		a = adapter(
			overrides={
				"Item": {
					"entity": "inventoryItems",
					"key_fields": "Description",
					"label_fields": "ItemNumber",
				}
			}
		)
		resolved = a.resolve("Item", "A widget")
		self.assertEqual(resolved.external_id, "A widget")
		self.assertEqual(resolved.label, "MTS-1")


if __name__ == "__main__":
	unittest.main()
