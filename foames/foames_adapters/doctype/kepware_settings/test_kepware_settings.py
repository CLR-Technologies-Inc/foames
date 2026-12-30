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

from foames.foames_adapters.kepware.client import ConfigClient
from foames.foames_adapters.kepware.fake import FakeKepware
from foames.tests_compat import IntegrationTestCase


class TestKepwareSettings(IntegrationTestCase):
	@staticmethod
	def settings(**values):
		doc = frappe.get_single("Kepware Settings")
		doc.update(
			{
				"enabled": 1,
				"base_url": "https://kep.plant.example:57512",
				"api_version": "v1",
				"auth_method": "Basic",
				"username": "foames",
				"password": "shh",
				**values,
			}
		)
		return doc

	def test_enabled_needs_an_https_base_url(self):
		with self.assertRaises(frappe.ValidationError):
			self.settings(base_url="").save()
		with self.assertRaises(frappe.ValidationError):
			self.settings(base_url="http://kep.plant.example:57512").save()

	def test_basic_needs_a_user_name(self):
		with self.assertRaises(frappe.ValidationError):
			self.settings(username="").save()

	def test_connection_reads_the_password_fields(self):
		doc = self.settings()
		doc.save()
		settings = frappe.get_single("Kepware Settings")
		connection = settings.client(transport=FakeKepware({"channels": {}}))
		self.assertIsInstance(connection, ConfigClient)
		self.assertEqual(connection.username, "foames")
		self.assertEqual(connection.password, "shh")
		self.assertEqual(connection.base_url, "https://kep.plant.example:57512")

	def test_connection_test_refuses_http_even_when_disabled(self):
		doc = self.settings(enabled=0, base_url="http://kep.plant.example:57412")
		doc.save()
		no_request = AssertionError("no request may carry the credentials over HTTP")
		with patch.object(type(doc), "client", side_effect=no_request):
			with self.assertRaises(frappe.ValidationError):
				doc.test_connection()
