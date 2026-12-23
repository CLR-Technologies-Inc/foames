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

from foames.foames_adapters.acumatica.adapter import AcumaticaAdapter
from foames.foames_adapters.acumatica.entities import DEFAULT_ENTITIES, spec_from_override
from foames.foames_adapters.acumatica.fake import FakeAcumatica, field, row
from foames.foames_adapters.acumatica.rest import Connection, RestClient
from foames.foames_adapters.base import AdapterError, AdapterUnavailable


class Settings:
	"""A stand-in for the Acumatica Settings DocType, with injectable rows and transport."""

	def __init__(self, enabled=1, instance_url="https://acme.example.com/AcumaticaDB", overrides=None):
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
				client_id="guid@Tenant",
				client_secret="shh",
				username="foames",
				password="pw",
			),
			transport=transport,
		)


def entities():
	return {
		("Default", "StockItem"): [
			row(InventoryID="ST-1", InventoryCD="WIDGET", Description="A widget"),
			row(InventoryID="ST-2", InventoryCD="Sprocket"),
		],
		("Default", "Warehouse"): [row(WarehouseID="MAIN", Description="Main warehouse")],
		("Manufacturing", "ProductionOrder"): [
			row(ProductionNbr="AM000037", InventoryID="FG-1", Status="Open")
		],
		("Manufacturing", "ProductionOrderDetail"): [
			row(
				ProductionNbr="AM000037",
				Operations=[
					{"OperationNbr": field("0010"), "WorkCenter": field("WC70"), "Qty": field(10)},
					{"OperationNbr": field("0020"), "WorkCenter": field("WC10"), "Qty": field(4)},
				],
			)
		],
	}


def adapter(fake=None, **settings_kwargs):
	return AcumaticaAdapter(settings=Settings(**settings_kwargs), transport=fake or FakeAcumatica(entities()))


class TestAdapter(unittest.TestCase):
	def test_resolves_an_item(self):
		resolved = adapter().resolve("Item", "ST-1")
		self.assertEqual(resolved.reference_type, "Item")
		self.assertEqual(resolved.external_id, "ST-1")
		self.assertEqual(resolved.label, "WIDGET")
		self.assertEqual(resolved.data["record"]["Description"], "A widget")

	def test_missing_record_resolves_to_none(self):
		self.assertIsNone(adapter().resolve("Item", "NOPE"))

	def test_location_resolves_to_a_warehouse(self):
		resolved = adapter().resolve("Location", "MAIN")
		self.assertEqual(resolved.label, "Main warehouse")

	def test_work_order_resolves_on_the_manufacturing_endpoint(self):
		fake = FakeAcumatica(entities())
		resolved = adapter(fake).resolve("Work Order", "AM000037")
		self.assertEqual(resolved.label, "AM000037")
		self.assertTrue(any("/entity/Manufacturing/" in url for _m, url, _h, _b, _t in fake.requests))

	def test_job_card_resolves_an_operation(self):
		resolved = adapter().resolve("Job Card", "AM000037|0020")
		self.assertEqual(resolved.external_id, "AM000037|0020")
		self.assertEqual(resolved.label, "AM000037 / 0020")
		self.assertEqual(resolved.data["child"]["WorkCenter"], "WC10")

	def test_job_card_with_unknown_operation_resolves_to_none(self):
		self.assertIsNone(adapter().resolve("Job Card", "AM000037|0099"))

	def test_bad_id_shape_is_an_adapter_error(self):
		with self.assertRaises(AdapterError):
			adapter().resolve("Item", "A|B")
		with self.assertRaises(AdapterError):
			adapter().resolve("Job Card", "AM000037")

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
					"entity": "StockItem",
					"key_fields": "InventoryCD",
					"label_fields": "Description",
				}
			}
		)
		resolved = a.resolve("Item", "WIDGET")
		self.assertEqual(resolved.external_id, "WIDGET")
		self.assertEqual(resolved.label, "A widget")


if __name__ == "__main__":
	unittest.main()
