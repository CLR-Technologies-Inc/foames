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
import urllib.parse

from foames.foames_adapters.acumatica.fake import FakeAcumatica, field, row
from foames.foames_adapters.acumatica.rest import (
	AcumaticaError,
	Connection,
	Response,
	RestClient,
	odata_quote,
	token_from,
	unwrap,
)


def client(fake=None, **kwargs):
	connection = Connection(
		instance_url="https://acme.example.com/AcumaticaDB",
		client_id="guid@Tenant",
		client_secret="shh",
		username="foames",
		password="pw",
		**kwargs,
	)
	return RestClient(connection, transport=fake or FakeAcumatica())


class TestToken(unittest.TestCase):
	def test_password_grant_posts_form_and_caches_token(self):
		fake = FakeAcumatica()
		c = client(fake)
		self.assertEqual(c.access_token(), "test-token")
		self.assertEqual(c.access_token(), "test-token")
		self.assertEqual(fake.tokens_issued, 1)
		method, url, _headers, body = fake.requests[0]
		self.assertEqual(method, "POST")
		self.assertTrue(url.endswith("/AcumaticaDB/identity/connect/token"))
		form = urllib.parse.parse_qs(body.decode())
		self.assertEqual(
			form["grant_type"],
			["password"],
		)
		self.assertEqual(form["client_id"], ["guid@Tenant"])
		self.assertEqual(form["username"], ["foames"])

	def test_scope_is_sent_when_configured(self):
		fake = FakeAcumatica()
		client(fake, scope="api").access_token()
		form = urllib.parse.parse_qs(fake.requests[0][3].decode())
		self.assertEqual(form["scope"], ["api"])

	def test_rejected_login_is_not_transient(self):
		fake = FakeAcumatica(status=400)
		with self.assertRaises(AcumaticaError) as ctx:
			client(fake).access_token()
		self.assertFalse(ctx.exception.transient)
		self.assertIn("HTTP 400", str(ctx.exception))

	def test_token_from(self):
		self.assertEqual(token_from({"access_token": "abc"}), "abc")
		self.assertIsNone(token_from({"error": "invalid_grant"}))


class TestEntity(unittest.TestCase):
	def test_entity_by_keys_builds_filter_and_unwraps(self):
		fake = FakeAcumatica(
			{
				("Default", "StockItem"): [
					row(InventoryID="ST-1", InventoryCD="WIDGET", Description="A widget")
				]
			}
		)
		rows = client(fake).entity_by_keys("StockItem", {"InventoryID": "ST-1"})
		self.assertEqual(len(rows), 1)
		self.assertEqual(rows[0]["InventoryCD"], "WIDGET")
		self.assertEqual(rows[0]["Description"], "A widget")
		_method, url, headers, _ = fake.requests[-1]
		self.assertIn("/entity/Default/26.200.001/StockItem", url)
		self.assertIn("%24filter", url)
		self.assertIn("ST-1", url)
		self.assertEqual(headers["Authorization"], "Bearer test-token")

	def test_missing_entity_returns_empty(self):
		fake = FakeAcumatica({("Default", "StockItem"): [row(InventoryID="ST-1")]})
		rows = client(fake).entity_by_keys("StockItem", {"InventoryID": "NOPE"})
		self.assertEqual(rows, [])

	def test_company_parameter_is_sent(self):
		fake = FakeAcumatica({("Default", "StockItem"): [row(InventoryID="ST-1")]})
		client(fake, company="MyTenant").entity_by_keys("StockItem", {"InventoryID": "ST-1"})
		self.assertIn("company=MyTenant", fake.requests[-1][1])

	def test_expand_reaches_the_query(self):
		fake = FakeAcumatica({("Manufacturing", "ProductionOrderDetail"): [row(ProductionNbr="AM1")]})
		client(fake).entity_by_keys(
			"ProductionOrderDetail", {"ProductionNbr": "AM1"}, endpoint="Manufacturing", expand="Operations"
		)
		self.assertIn("%24expand=Operations", fake.requests[-1][1])

	def test_401_refreshes_the_token_once(self):
		class Flaky(FakeAcumatica):
			def __init__(self):
				super().__init__({("Default", "StockItem"): [row(InventoryID="ST-1")]})
				self.calls = 0

			def _entity(self, endpoint, entity, query):
				self.calls += 1
				if self.calls == 1:
					return Response(401, {}, b"")
				return super()._entity(endpoint, entity, query)

		fake = Flaky()
		rows = client(fake).entity_by_keys("StockItem", {"InventoryID": "ST-1"})
		self.assertEqual(len(rows), 1)
		self.assertEqual(fake.tokens_issued, 2)

	def test_server_error_is_transient(self):
		class Down(FakeAcumatica):
			@staticmethod
			def _entity(endpoint, entity, query):
				return Response(503, {}, b"")

		with self.assertRaises(AcumaticaError) as ctx:
			client(Down()).entity_by_keys("StockItem", {"InventoryID": "ST-1"})
		self.assertTrue(ctx.exception.transient)

	def test_swagger_reads_the_openapi_schema(self):
		fake = FakeAcumatica()
		data = client(fake).swagger()
		self.assertEqual(data["openapi"], "3.0.0")
		self.assertIn("/entity/Default/26.200.001/swagger.json", fake.requests[-1][1])


class TestHelpers(unittest.TestCase):
	def test_unwrap_scalars_and_children(self):
		wrapped = {"A": field(1), "B": field({"C": field("x")}), "D": [field(2)]}
		self.assertEqual(unwrap(wrapped), {"A": 1, "B": {"C": "x"}, "D": [2]})

	def test_odata_quote_escapes(self):
		self.assertEqual(odata_quote("O'Brien"), "'O''Brien'")


class TestRedirects(unittest.TestCase):
	def test_a_redirect_is_an_error_and_not_an_empty_read(self):
		fake = FakeAcumatica()

		def transport(method, url, headers, body, timeout):
			if "/identity/connect/token" in url:
				return fake(method, url, headers, body, timeout)
			return Response(302, {"Location": "https://elsewhere.example.net/"}, b"")

		with self.assertRaises(AcumaticaError):
			client(transport).get("entity/Default/26.200.001/StockItem")


if __name__ == "__main__":
	unittest.main()
