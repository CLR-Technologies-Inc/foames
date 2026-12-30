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
from foames.foames_adapters.oracle_fusion import ADAPTER_KEY
from foames.tests_compat import IntegrationTestCase


class TestOracleFusionSettings(IntegrationTestCase):
	@staticmethod
	def settings(**values):
		doc = frappe.get_single("Oracle Fusion Settings")
		doc.update(
			{
				"enabled": 1,
				"instance_url": "https://acme.fa.us2.oraclecloud.com",
				"api_version": "11.13.18.05",
				"auth_method": "oauth2",
				"client_id": "client-id",
				"client_secret": "shh",
				"token_url": "https://idcs-xxx.identity.oraclecloud.com/oauth2/v1/token",
				"entity_mappings": [],
				**values,
			}
		)
		return doc

	def test_registered_and_available_when_enabled(self):
		self.settings().save()
		systems = {row["key"]: row for row in get_available_erp_systems()}
		self.assertEqual(systems[ADAPTER_KEY]["label"], "Oracle Fusion")
		self.assertTrue(systems[ADAPTER_KEY]["available"])
		self.settings(enabled=0).save()
		self.assertFalse(get_adapter(ADAPTER_KEY).is_available())

	def test_enabled_needs_an_https_instance_url(self):
		with self.assertRaises(frappe.ValidationError):
			self.settings(instance_url="").save()
		with self.assertRaises(frappe.ValidationError):
			self.settings(instance_url="http://acme.fa.us2.oraclecloud.com").save()

	def test_oauth_needs_client_id_and_token_url(self):
		with self.assertRaises(frappe.ValidationError):
			self.settings(client_id="").save()
		with self.assertRaises(frappe.ValidationError):
			self.settings(token_url="").save()

	def test_basic_needs_a_user_name(self):
		with self.assertRaises(frappe.ValidationError):
			self.settings(auth_method="basic", username="").save()

	def test_mapping_rows_are_checked_for_duplicates(self):
		doc = self.settings()
		doc.append(
			"entity_mappings",
			{"reference_type": "Item", "entity": "inventoryItems", "key_fields": "ItemNumber"},
		)
		doc.append("entity_mappings", {"reference_type": "Item", "entity": "other", "key_fields": "ID"})
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_mapping_row_needs_entity_and_key_fields(self):
		doc = self.settings()
		doc.append("entity_mappings", {"reference_type": "Item", "entity": "", "key_fields": "ItemNumber"})
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_entity_specs_merge_defaults_and_overrides(self):
		doc = self.settings()
		doc.append(
			"entity_mappings",
			{
				"reference_type": "Item",
				"entity": "inventoryItems",
				"key_fields": "Description",
				"label_fields": "ItemNumber",
			},
		)
		doc.save()
		specs = frappe.get_single("Oracle Fusion Settings").entity_specs()
		self.assertEqual(specs["Item"].key_fields, ("Description",))
		self.assertEqual(specs["Item"].label_fields, ("ItemNumber",))
		self.assertEqual(specs["Work Order"].entity, "workOrders")

	def test_connection_reads_the_password_fields(self):
		doc = self.settings()
		doc.save()
		connection = frappe.get_single("Oracle Fusion Settings").connection()
		self.assertEqual(
			(
				connection.instance_url,
				connection.api_version,
				connection.auth_method,
				connection.client_id,
				connection.client_secret,
				connection.token_url,
			),
			(
				"https://acme.fa.us2.oraclecloud.com",
				"11.13.18.05",
				"oauth2",
				"client-id",
				"shh",
				"https://idcs-xxx.identity.oraclecloud.com/oauth2/v1/token",
			),
		)

	def test_connection_test_refuses_http_even_when_disabled(self):
		doc = self.settings(enabled=0, instance_url="http://acme.fa.us2.oraclecloud.com")
		doc.save()
		no_request = AssertionError("no request may carry the credentials over HTTP")
		with patch.object(type(doc), "client", side_effect=no_request):
			with self.assertRaises(frappe.ValidationError):
				doc.test_connection()

	def test_connection_test_refuses_an_http_token_url(self):
		doc = self.settings(enabled=0, token_url="http://idcs-xxx.identity.oraclecloud.com/oauth2/v1/token")
		doc.save()
		no_request = AssertionError("no request may carry the credentials over HTTP")
		with patch.object(type(doc), "client", side_effect=no_request):
			with self.assertRaises(frappe.ValidationError):
				doc.test_connection()
