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

import base64
import unittest
import urllib.parse

from foames.foames_adapters.oracle_fusion.fake import FakeFusion
from foames.foames_adapters.oracle_fusion.rest import (
	AUTH_BASIC,
	Connection,
	FusionError,
	Response,
	RestClient,
	q_clause,
	token_from,
)


def client(fake=None, **kwargs):
	defaults = {
		"instance_url": "https://acme.fa.us2.oraclecloud.com",
		"auth_method": "oauth2",
		"client_id": "client-id",
		"client_secret": "shh",
		"token_url": "https://idcs-xxx.identity.oraclecloud.com/oauth2/v1/token",
	}
	defaults.update(kwargs)
	return RestClient(Connection(**defaults), transport=fake or FakeFusion())


class TestToken(unittest.TestCase):
	def test_client_credentials_posts_form_and_caches_token(self):
		fake = FakeFusion()
		c = client(fake)
		self.assertEqual(c.access_token(), "test-token")
		self.assertEqual(c.access_token(), "test-token")
		self.assertEqual(fake.tokens_issued, 1)
		method, url, _headers, body = fake.requests[0]
		self.assertEqual(method, "POST")
		self.assertEqual(url, "https://idcs-xxx.identity.oraclecloud.com/oauth2/v1/token")
		form = urllib.parse.parse_qs(body.decode())
		self.assertEqual(form["grant_type"], ["client_credentials"])
		self.assertEqual(form["client_id"], ["client-id"])
		self.assertEqual(form["client_secret"], ["shh"])

	def test_scope_is_sent_when_configured(self):
		fake = FakeFusion()
		client(fake, scope="api").access_token()
		form = urllib.parse.parse_qs(fake.requests[0][3].decode())
		self.assertEqual(form["scope"], ["api"])

	def test_missing_token_url_is_an_error(self):
		with self.assertRaises(FusionError):
			client(FakeFusion(), token_url="").access_token()

	def test_rejected_login_is_not_transient(self):
		fake = FakeFusion(status=400)
		with self.assertRaises(FusionError) as ctx:
			client(fake).access_token()
		self.assertFalse(ctx.exception.transient)
		self.assertIn("HTTP 400", str(ctx.exception))

	def test_token_from(self):
		self.assertEqual(token_from({"access_token": "abc"}), "abc")
		self.assertIsNone(token_from({"error": "invalid_client"}))


class TestFind(unittest.TestCase):
	def test_find_builds_resource_url_and_unwraps_items(self):
		fake = FakeFusion({"items": [{"ItemNumber": "MTS-1", "Description": "Bolt"}]})
		rows = client(fake).find("items", query=q_clause("ItemNumber", "MTS-1"))
		self.assertEqual(rows, [{"ItemNumber": "MTS-1", "Description": "Bolt"}])
		_method, url, headers, _ = fake.requests[-1]
		self.assertIn("/fscmRestApi/resources/11.13.18.05/items", url)
		self.assertIn("onlyData=true", url)
		self.assertIn("ItemNumber", urllib.parse.unquote(url))
		self.assertEqual(headers["Authorization"], "Bearer test-token")

	def test_missing_resource_returns_empty(self):
		fake = FakeFusion({"items": [{"ItemNumber": "MTS-1"}]})
		rows = client(fake).find("items", query=q_clause("ItemNumber", "NOPE"))
		self.assertEqual(rows, [])

	def test_unknown_resource_is_a_404_error(self):
		fake = FakeFusion({"items": []})
		with self.assertRaises(FusionError) as ctx:
			client(fake).find("noSuchResource")
		self.assertFalse(ctx.exception.transient)
		self.assertIn("HTTP 404", str(ctx.exception))

	def test_collection_pages_until_limit(self):
		rows = [{"ItemNumber": f"I-{i}"} for i in range(5)]
		fake = FakeFusion({"items": rows})
		out = client(fake).collection("items", limit=3, page_size=2)
		self.assertEqual(len(out), 3)
		self.assertEqual(out[0]["ItemNumber"], "I-0")

	def test_collection_keeps_paging_when_the_pod_shortens_a_page(self):
		rows = [{"ItemNumber": f"I-{i}"} for i in range(5)]
		out = client(FakeFusion({"items": rows}, page_cap=1)).collection("items", limit=3, page_size=2)
		self.assertEqual([row["ItemNumber"] for row in out], ["I-0", "I-1", "I-2"])

	def test_401_refreshes_the_token_once(self):
		class Flaky(FakeFusion):
			def __init__(self):
				super().__init__({"items": [{"ItemNumber": "MTS-1"}]})
				self.calls = 0

			def _resource(self, resource, query):
				self.calls += 1
				if self.calls == 1:
					return Response(401, {}, b"")
				return super()._resource(resource, query)

		fake = Flaky()
		rows = client(fake).find("items")
		self.assertEqual(len(rows), 1)
		self.assertEqual(fake.tokens_issued, 2)

	def test_server_error_is_transient(self):
		class Down(FakeFusion):
			@staticmethod
			def _resource(resource, query):
				return Response(503, {}, b"")

		with self.assertRaises(FusionError) as ctx:
			client(Down()).find("items")
		self.assertTrue(ctx.exception.transient)

	def test_basic_auth_sends_no_token_request(self):
		fake = FakeFusion({"items": []})
		c = client(
			fake,
			auth_method=AUTH_BASIC,
			username="foames",
			password="pw",
		)
		c.find("items")
		self.assertEqual(fake.tokens_issued, 0)
		_method, _url, headers, _ = fake.requests[-1]
		expected = "Basic " + base64.b64encode(b"foames:pw").decode()
		self.assertEqual(headers["Authorization"], expected)


class TestHelpers(unittest.TestCase):
	def test_q_clause_escapes_quotes(self):
		self.assertEqual(q_clause("ItemNumber", 'A"B'), 'ItemNumber="A\\"B"')


class TestRedirects(unittest.TestCase):
	def test_a_redirect_is_an_error_and_not_an_empty_read(self):
		fake = FakeFusion({"items": []})

		def transport(method, url, headers, body, timeout):
			if "oauth2/v1/token" in url:
				return fake(method, url, headers, body, timeout)
			return Response(302, {"Location": "https://elsewhere.example.net/"}, b"")

		with self.assertRaises(FusionError):
			client(transport).find("items")


if __name__ == "__main__":
	unittest.main()
