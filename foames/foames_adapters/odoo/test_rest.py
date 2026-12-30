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

import json
import unittest

from foames.foames_adapters.odoo.fake import FakeOdoo
from foames.foames_adapters.odoo.rest import (
	Connection,
	OdooError,
	Response,
	RestClient,
)


def client(fake=None, **kwargs):
	defaults = {
		"instance_url": "https://odoo.example.com",
		"database": "mydb",
		"api_key": "test-key",
	}
	defaults.update(kwargs)
	return RestClient(Connection(**defaults), transport=fake or FakeOdoo())


class TestCall(unittest.TestCase):
	def test_posts_to_json2_with_bearer_and_database(self):
		fake = FakeOdoo({"res.partner": {1: {"name": "Deco Addict"}}})
		rows = client(fake).search_read("res.partner", fields=["name"])
		self.assertEqual(len(rows), 1)
		method, url, headers, body = fake.requests[0]
		self.assertEqual(method, "POST")
		self.assertEqual(url, "https://odoo.example.com/json/2/res.partner/search_read")
		self.assertEqual(headers["Authorization"], "bearer test-key")
		self.assertEqual(headers["X-Odoo-Database"], "mydb")
		params = json.loads(body.decode())
		self.assertFalse(params.get("domain"))
		self.assertEqual(params["fields"], ["name"])

	def test_database_header_omitted_when_empty(self):
		fake = FakeOdoo({"res.partner": {1: {"name": "x"}}})
		client(fake, database="").search_read("res.partner")
		self.assertNotIn("X-Odoo-Database", fake.requests[0][2])

	def test_search_read_applies_domain_fields_and_limit(self):
		fake = FakeOdoo(
			{
				"product.product": {
					1: {"default_code": "AL-1", "name": "Bolt"},
					2: {"default_code": "AL-2", "name": "Nut"},
				}
			}
		)
		rows = client(fake).search_read(
			"product.product",
			domain=[["default_code", "=", "AL-2"]],
			fields=["name"],
			limit=1,
		)
		self.assertEqual(rows, [{"id": 2, "name": "Nut"}])

	def test_read_fetches_records_by_id(self):
		fake = FakeOdoo({"res.partner": {7: {"name": "Deco", "email": "d@x"}}})
		rows = client(fake).read("res.partner", ids=[7], fields=["name"])
		self.assertEqual(rows, [{"id": 7, "name": "Deco"}])

	def test_write_methods_are_refused(self):
		fake = FakeOdoo({"res.partner": {1: {"name": "x"}}})
		with self.assertRaises(OdooError):
			client(fake).call("res.partner", "create", {"name": "x"})

	def test_unknown_model_is_not_found(self):
		fake = FakeOdoo()
		with self.assertRaises(OdooError) as ctx:
			client(fake).search_read("no.such.model")
		self.assertIn("HTTP 404", str(ctx.exception))

	def test_server_error_is_transient(self):
		class Down(FakeOdoo):
			def __call__(self, method, url, headers, body, timeout):
				return Response(503, {}, b"")

		with self.assertRaises(OdooError) as ctx:
			client(Down()).search_read("res.partner")
		self.assertTrue(ctx.exception.transient)

	def test_error_message_extracted(self):
		class Bad(FakeOdoo):
			def __call__(self, method, url, headers, body, timeout):
				return Response(
					400,
					{},
					json.dumps({"message": "Access Denied", "name": "odoo.exceptions.AccessError"}).encode(),
				)

		with self.assertRaises(OdooError) as ctx:
			client(Bad()).search_read("res.partner")
		self.assertIn("Access Denied", str(ctx.exception))
		self.assertFalse(ctx.exception.transient)


class TestDomain(unittest.TestCase):
	def test_operators(self):
		record = {"name": "Steel Bolt M8", "qty": 5}
		fake = FakeOdoo({"x.y": {1: record}})
		c = client(fake)
		self.assertEqual(c.search_read("x.y", domain=[["name", "ilike", "%bolt%"]]), [{"id": 1, **record}])
		self.assertEqual(c.search_read("x.y", domain=[["qty", ">", 3]]), [{"id": 1, **record}])
		self.assertEqual(c.search_read("x.y", domain=[["qty", "<", 3]]), [])
		self.assertEqual(
			c.search_read("x.y", domain=[["name", "in", ["a", "Steel Bolt M8"]]]), [{"id": 1, **record}]
		)


class TestRedirects(unittest.TestCase):
	def test_a_redirect_is_an_error_and_not_an_empty_read(self):
		def transport(method, url, headers, body, timeout):
			return Response(302, {"Location": "https://elsewhere.example.net/"}, b"")

		with self.assertRaises(OdooError):
			client(transport).search_read("res.users", domain=[], fields=["name"], limit=1)


if __name__ == "__main__":
	unittest.main()
