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

import frappe

from foames.foames_adapters import get_adapter, get_available_erp_systems
from foames.foames_adapters.fiix import ADAPTER_KEY
from foames.foames_adapters.fiix.client import FiixClient
from foames.foames_adapters.fiix.fake import FakeFiix, find_response, ok
from foames.tests_compat import IntegrationTestCase


class TestFiixSettings(IntegrationTestCase):
	@staticmethod
	def settings(**values):
		doc = frappe.get_single("Fiix Settings")
		doc.update(
			{
				"enabled": 1,
				"base_url": "https://acme.macmms.com",
				"app_key": "macmmsackp-app",
				"access_key": "macmmsaakp-access",
				"secret_key": "s3cret",
				"entity_mappings": [],
				**values,
			}
		)
		return doc

	def test_registered_and_available_when_enabled(self):
		self.settings().save()
		systems = {row["key"]: row for row in get_available_erp_systems()}
		self.assertEqual(systems[ADAPTER_KEY]["label"], "Fiix")
		self.assertTrue(systems[ADAPTER_KEY]["available"])
		self.settings(enabled=0).save()
		self.assertFalse(get_adapter(ADAPTER_KEY).is_available())

	def test_enabled_needs_an_https_base_url(self):
		with self.assertRaises(frappe.ValidationError):
			self.settings(base_url="").save()
		with self.assertRaises(frappe.ValidationError):
			self.settings(base_url="http://acme.macmms.com").save()

	def test_enabled_needs_the_api_keys(self):
		with self.assertRaises(frappe.ValidationError):
			self.settings(app_key="").save()
		with self.assertRaises(frappe.ValidationError):
			self.settings(access_key="").save()
		with self.assertRaises(frappe.ValidationError):
			self.settings(secret_key="").save()

	def test_mapping_rows_are_checked_for_duplicates(self):
		doc = self.settings()
		doc.append("entity_mappings", {"reference_type": "Item", "class_name": "Product"})
		doc.append("entity_mappings", {"reference_type": "Item", "class_name": "Asset"})
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_entity_specs_merge_defaults_and_overrides(self):
		doc = self.settings()
		doc.append(
			"entity_mappings",
			{"reference_type": "Item", "class_name": "Product", "label_field": "strCode"},
		)
		doc.save()
		specs = frappe.get_single("Fiix Settings").entity_specs()
		self.assertEqual(specs["Item"].class_name, "Product")
		self.assertEqual(specs["Item"].label_field, "strCode")
		self.assertEqual(specs["Asset"].class_name, "Asset")

	def test_connection_reads_the_password_field(self):
		doc = self.settings()
		doc.save()
		settings = frappe.get_single("Fiix Settings")
		connection = settings.connection()
		self.assertEqual(
			(connection.base_url, connection.app_key, connection.access_key, connection.secret_key),
			("https://acme.macmms.com", "macmmsackp-app", "macmmsaakp-access", "s3cret"),
		)
		client = settings.client(transport=FakeFiix().on("FindRequest", ok(find_response([]))))
		self.assertIsInstance(client, FiixClient)
		self.assertEqual(client.find("Asset"), [])
