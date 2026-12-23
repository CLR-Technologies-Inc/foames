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
from foames.foames_adapters.deltav_edge import ADAPTER_KEY
from foames.tests_compat import IntegrationTestCase


class TestDeltaVEdgeSettings(IntegrationTestCase):
	@staticmethod
	def settings(**values):
		doc = frappe.get_single("DeltaV Edge Settings")
		doc.update(
			{
				"enabled": 1,
				"edge_url": "https://edge.plant.example",
				"auth_method": "Profile",
				"username": "foames",
				"password": "s3cret",
				"system_name": "PH-MS-EDGE-PP_S",
				"entity_mappings": [],
				**values,
			}
		)
		return doc

	def test_registered_and_available_when_enabled(self):
		self.settings().save()
		systems = {row["key"]: row for row in get_available_erp_systems()}
		self.assertEqual(systems[ADAPTER_KEY]["label"], "Emerson DeltaV Edge")
		self.assertTrue(systems[ADAPTER_KEY]["available"])
		self.settings(enabled=0).save()
		self.assertFalse(get_adapter(ADAPTER_KEY).is_available())

	def test_enabled_needs_an_https_edge_url(self):
		with self.assertRaises(frappe.ValidationError):
			self.settings(edge_url="").save()
		with self.assertRaises(frappe.ValidationError):
			self.settings(edge_url="http://edge.plant.example").save()

	def test_mapping_rows_are_checked_for_duplicates(self):
		doc = self.settings()
		doc.append("entity_mappings", {"reference_type": "Item", "entity_kinds": "Parameter"})
		doc.append("entity_mappings", {"reference_type": "Item", "entity_kinds": "Area"})
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_entity_specs_merge_defaults_and_overrides(self):
		doc = self.settings()
		doc.append(
			"entity_mappings",
			{"reference_type": "Item", "entity_kinds": "Parameter", "label_field": "longDescription"},
		)
		doc.save()
		specs = frappe.get_single("DeltaV Edge Settings").entity_specs()
		self.assertEqual(specs["Item"].kinds, ("Parameter",))
		self.assertEqual(specs["Item"].label_field, "longDescription")
		self.assertEqual(specs["Asset"].kinds, ("Equipment Module", "Unit Module"))

	def test_connection_reads_the_password_field(self):
		doc = self.settings()
		doc.save()
		connection = frappe.get_single("DeltaV Edge Settings").connection()
		self.assertEqual(
			(connection.edge_url, connection.username, connection.password, connection.auth_method),
			("https://edge.plant.example", "foames", "s3cret", "Profile"),
		)
