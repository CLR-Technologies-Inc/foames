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
from foames.foames_adapters.odoo.adapter import OdooAdapter
from foames.foames_adapters.odoo.entities import DEFAULT_MODELS, spec_from_override
from foames.foames_adapters.odoo.fake import FakeOdoo
from foames.foames_adapters.odoo.rest import Connection, Response, RestClient


class Settings:
	"""A stand-in for the Odoo Settings DocType, with injectable models."""

	def __init__(self, enabled=1, instance_url="https://odoo.example.com", overrides=None):
		self.enabled = enabled
		self.instance_url = instance_url
		self._overrides = overrides or {}

	def model_specs(self):
		specs = dict(DEFAULT_MODELS)
		for reference_type, row_data in self._overrides.items():
			specs[reference_type] = spec_from_override(row_data)
		return specs

	def client(self, transport=None):
		return RestClient(
			Connection(
				instance_url=self.instance_url,
				database="mydb",
				api_key="test-key",
			),
			transport=transport,
		)


def models():
	return {
		"product.product": {
			1: {"default_code": "AL-100", "name": "Steel Bolt M8", "display_name": "Steel Bolt M8"},
			2: {"default_code": "AL-200", "name": "Hex Nut M8", "display_name": "Hex Nut M8"},
		},
		"stock.location": {
			10: {"complete_name": "WH/Stock", "name": "Stock", "usage": "internal"},
			11: {"complete_name": "WH/Stock/Shelf 1", "name": "Shelf 1", "usage": "internal"},
			12: {"complete_name": "Partners/Customers", "name": "Customers", "usage": "customer"},
		},
		"mrp.workcenter": {
			20: {"name": "Assembly Line 1", "display_name": "Assembly Line 1"},
		},
		"mrp.production": {
			30: {"name": "WH/MO/00001", "product_id": [1, "Steel Bolt M8"], "display_name": "WH/MO/00001"},
		},
		"mrp.workorder": {
			40: {
				"name": "WH/MO/00001/OP1",
				"workcenter_id": [20, "Assembly Line 1"],
				"display_name": "WH/MO/00001/OP1",
			},
		},
	}


def adapter(fake=None, **settings_kwargs):
	return OdooAdapter(settings=Settings(**settings_kwargs), transport=fake or FakeOdoo(models()))


class TestAdapter(unittest.TestCase):
	def test_resolves_an_item_by_default_code(self):
		resolved = adapter().resolve("Item", "AL-100")
		self.assertEqual(resolved.reference_type, "Item")
		self.assertEqual(resolved.external_id, "AL-100")
		self.assertEqual(resolved.label, "Steel Bolt M8")
		self.assertEqual(resolved.data["model"], "product.product")

	def test_missing_record_resolves_to_none(self):
		self.assertIsNone(adapter().resolve("Item", "NOPE"))

	def test_location_respects_the_internal_usage_domain(self):
		resolved = adapter().resolve("Location", "WH/Stock")
		self.assertEqual(resolved.label, "WH/Stock")
		# A customer location must not resolve even though its name is unique.
		self.assertIsNone(adapter().resolve("Location", "Partners/Customers"))

	def test_workstation_and_work_order(self):
		self.assertEqual(adapter().resolve("Workstation", "Assembly Line 1").label, "Assembly Line 1")
		resolved = adapter().resolve("Work Order", "WH/MO/00001")
		self.assertEqual(resolved.label, "WH/MO/00001")

	def test_job_card_resolves_a_workorder_by_id(self):
		resolved = adapter().resolve("Job Card", "40")
		self.assertEqual(resolved.external_id, "40")
		self.assertEqual(resolved.label, "WH/MO/00001/OP1")

	def test_job_card_is_not_looked_up_by_its_shared_operation_name(self):
		self.assertIsNone(adapter().resolve("Job Card", "WH/MO/00001/OP1"))

	def test_unavailable_without_instance_url(self):
		self.assertFalse(adapter(instance_url="").is_available())
		self.assertFalse(adapter(enabled=0).is_available())

	def test_unsupported_type_is_rejected(self):
		with self.assertRaises(AdapterError):
			adapter().resolve("Batch", "X")

	def test_site_mapping_overrides_a_default(self):
		a = adapter(
			overrides={
				"Item": {"model": "product.product", "lookup_field": "name"},
			}
		)
		resolved = a.resolve("Item", "Steel Bolt M8")
		self.assertEqual(resolved.external_id, "Steel Bolt M8")
		self.assertEqual(resolved.label, "Steel Bolt M8")


class TestErrors(unittest.TestCase):
	def test_transient_error_becomes_unavailable(self):
		class Down(FakeOdoo):
			def __call__(self, method, url, headers, body, timeout):
				return Response(503, {}, b"")

		with self.assertRaises(AdapterUnavailable):
			adapter(Down()).resolve("Item", "AL-100")


if __name__ == "__main__":
	unittest.main()
