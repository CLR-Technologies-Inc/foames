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

from unittest.mock import patch

import frappe

from foames.foames_adapters import get_adapter, get_available_erp_systems
from foames.foames_adapters.odoo import ADAPTER_KEY
from foames.tests_compat import IntegrationTestCase


class TestOdooSettings(IntegrationTestCase):
	@staticmethod
	def settings(**values):
		doc = frappe.get_single("Odoo Settings")
		doc.update(
			{
				"enabled": 1,
				"instance_url": "https://odoo.example.com",
				"database": "mydb",
				"api_key": "test-key",
				"model_mappings": [],
				**values,
			}
		)
		return doc

	def test_registered_and_available_when_enabled(self):
		self.settings().save()
		systems = {row["key"]: row for row in get_available_erp_systems()}
		self.assertEqual(systems[ADAPTER_KEY]["label"], "Odoo")
		self.assertTrue(systems[ADAPTER_KEY]["available"])
		self.settings(enabled=0).save()
		self.assertFalse(get_adapter(ADAPTER_KEY).is_available())

	def test_enabled_needs_an_https_instance_url(self):
		with self.assertRaises(frappe.ValidationError):
			self.settings(instance_url="").save()
		with self.assertRaises(frappe.ValidationError):
			self.settings(instance_url="http://odoo.example.com").save()

	def test_enabled_needs_a_database_name(self):
		with self.assertRaises(frappe.ValidationError):
			self.settings(database="").save()

	def test_mapping_rows_are_checked_for_duplicates(self):
		doc = self.settings()
		doc.append("model_mappings", {"reference_type": "Item", "model": "product.product"})
		doc.append("model_mappings", {"reference_type": "Item", "model": "product.template"})
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_mapping_row_needs_a_model(self):
		doc = self.settings()
		doc.append("model_mappings", {"reference_type": "Item", "model": ""})
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_mapping_row_needs_valid_domain_json(self):
		doc = self.settings()
		doc.append(
			"model_mappings", {"reference_type": "Item", "model": "product.product", "domain": "not json"}
		)
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_model_specs_merge_defaults_and_overrides(self):
		doc = self.settings()
		doc.append(
			"model_mappings",
			{
				"reference_type": "Item",
				"model": "product.product",
				"lookup_field": "name",
				"label_fields": "name, description",
			},
		)
		doc.save()
		specs = frappe.get_single("Odoo Settings").model_specs()
		self.assertEqual(specs["Item"].lookup_field, "name")
		self.assertEqual(specs["Item"].label_fields, ("name", "description"))
		self.assertEqual(specs["Work Order"].model, "mrp.production")

	def test_connection_reads_the_password_field(self):
		doc = self.settings()
		doc.save()
		connection = frappe.get_single("Odoo Settings").connection()
		self.assertEqual(
			(connection.instance_url, connection.database, connection.api_key),
			("https://odoo.example.com", "mydb", "test-key"),
		)

	def test_connection_test_refuses_http_even_when_disabled(self):
		doc = self.settings(enabled=0, instance_url="http://odoo.example.com")
		doc.save()
		no_request = AssertionError("no request may carry the credentials over HTTP")
		with patch.object(type(doc), "client", side_effect=no_request):
			with self.assertRaises(frappe.ValidationError):
				doc.test_connection()
