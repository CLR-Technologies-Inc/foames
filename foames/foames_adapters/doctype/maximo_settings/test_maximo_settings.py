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
from foames.foames_adapters.maximo import ADAPTER_KEY
from foames.foames_adapters.maximo.client import MaximoClient
from foames.foames_adapters.maximo.fake import FakeMaximo, collection, ok
from foames.tests_compat import IntegrationTestCase


class TestMaximoSettings(IntegrationTestCase):
	@staticmethod
	def settings(**values):
		doc = frappe.get_single("Maximo Settings")
		doc.update(
			{
				"enabled": 1,
				"base_url": "https://maximo.example.com/maximo",
				"auth_method": "API Key",
				"api_key": "mxkey-123",
				"username": "",
				"password": "",
				"entity_mappings": [],
				**values,
			}
		)
		return doc

	def test_registered_and_available_when_enabled(self):
		self.settings().save()
		systems = {row["key"]: row for row in get_available_erp_systems()}
		self.assertEqual(systems[ADAPTER_KEY]["label"], "IBM Maximo")
		self.assertTrue(systems[ADAPTER_KEY]["available"])
		self.settings(enabled=0).save()
		self.assertFalse(get_adapter(ADAPTER_KEY).is_available())

	def test_enabled_needs_an_https_base_url(self):
		with self.assertRaises(frappe.ValidationError):
			self.settings(base_url="").save()
		with self.assertRaises(frappe.ValidationError):
			self.settings(base_url="http://maximo.example.com/maximo").save()

	def test_api_key_auth_needs_the_key(self):
		with self.assertRaises(frappe.ValidationError):
			self.settings(api_key="").save()

	def test_maxauth_needs_username_and_password(self):
		with self.assertRaises(frappe.ValidationError):
			self.settings(auth_method="MAXAUTH", api_key="", username="", password="").save()
		self.settings(auth_method="MAXAUTH", api_key="", username="WILSON", password="s3cret").save()

	def test_mapping_rows_are_checked_for_duplicates(self):
		doc = self.settings()
		doc.append("entity_mappings", {"reference_type": "Item", "object_structure": "mxapiitem"})
		doc.append("entity_mappings", {"reference_type": "Item", "object_structure": "mxapiasset"})
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_entity_specs_merge_defaults_and_overrides(self):
		doc = self.settings()
		doc.append(
			"entity_mappings",
			{
				"reference_type": "Work Order",
				"object_structure": "mxapiwodetail",
				"key_fields": "wonum",
				"label_fields": "description",
			},
		)
		doc.save()
		specs = frappe.get_single("Maximo Settings").entity_specs()
		self.assertEqual(specs["Work Order"].os_name, "mxapiwodetail")
		self.assertEqual(specs["Work Order"].key_fields, ("wonum",))
		self.assertEqual(specs["Asset"].os_name, "mxapiasset")

	def test_connection_reads_the_password_field(self):
		doc = self.settings()
		doc.save()
		settings = frappe.get_single("Maximo Settings")
		connection = settings.connection()
		self.assertEqual(
			(connection.base_url, connection.auth_method, connection.api_key),
			("https://maximo.example.com/maximo", "apikey", "mxkey-123"),
		)
		client = settings.client(transport=FakeMaximo().on("mxapiasset", ok(collection([]))))
		self.assertIsInstance(client, MaximoClient)
		self.assertEqual(client.find("mxapiasset")[0], [])

	def test_connection_test_refuses_http_even_when_disabled(self):
		doc = self.settings(enabled=0, base_url="http://maximo.example.com/maximo")
		doc.save()
		no_request = AssertionError("no request may carry the credentials over HTTP")
		with patch.object(type(doc), "client", side_effect=no_request):
			with self.assertRaises(frappe.ValidationError):
				doc.test_connection()
