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

"""The Maximo client against the scripted fake: request shape, auth headers, paging and
error classification. No Maximo server needed."""

import base64
import unittest

from foames.foames_adapters.maximo.client import (
	AUTH_MAXAUTH,
	Connection,
	MaximoClient,
	MaximoError,
	Response,
)
from foames.foames_adapters.maximo.fake import FakeMaximo, asset, collection, ok


def client(fake=None, **kwargs):
	connection = Connection(
		base_url=kwargs.pop("base_url", "https://maximo.example.com/maximo"),
		**kwargs,
	)
	return MaximoClient(connection, transport=fake or FakeMaximo())


def gets(fake):
	return [r for r in fake.requests if r["method"] == "GET"]


class TestRequestShape(unittest.TestCase):
	def test_collection_url_and_query(self):
		fake = FakeMaximo().on("mxapiasset", ok(collection([asset()])))
		members, info = client(fake).find("mxapiasset", select="assetnum", page_size=5)
		self.assertEqual(len(members), 1)
		request = gets(fake)[0]
		self.assertTrue(request["url"].startswith("https://maximo.example.com/maximo/oslc/os/mxapiasset?"))
		query = request["query"]
		self.assertEqual(query["lean"], "1")
		self.assertEqual(query["oslc.select"], "assetnum")
		self.assertEqual(query["oslc.pageSize"], "5")
		self.assertEqual(query["pageno"], "1")
		self.assertEqual(info["pagenum"], 1)

	def test_where_and_order_by_pass_through(self):
		fake = FakeMaximo().on("mxapiasset", ok(collection([])))
		client(fake).find(
			"mxapiasset",
			where="status = 'OPERATING'",
			order_by="assetnum",
		)
		query = gets(fake)[0]["query"]
		self.assertEqual(query["oslc.where"], "status = 'OPERATING'")
		self.assertEqual(query["oslc.orderBy"], "assetnum")

	def test_page_size_is_clamped(self):
		fake = FakeMaximo().on("mxapiasset", ok(collection([])))
		client(fake).find("mxapiasset", page_size=10**9, page=0)
		query = gets(fake)[0]["query"]
		self.assertEqual(query["oslc.pageSize"], "1000")
		self.assertEqual(query["pageno"], "1")

	def test_api_key_goes_in_the_apikey_header(self):
		fake = FakeMaximo().on("mxapiasset", ok(collection([asset()])))
		c = client(fake, api_key="mxkey-123")
		c.find("mxapiasset")
		self.assertEqual(gets(fake)[0]["headers"]["apikey"], "mxkey-123")
		self.assertNotIn("maxauth", gets(fake)[0]["headers"])

	def test_maxauth_is_base64_user_password(self):
		fake = FakeMaximo().on("mxapiasset", ok(collection([asset()])))
		c = client(fake, auth_method=AUTH_MAXAUTH, username="WILSON", password="s3cret")
		c.find("mxapiasset")
		headers = gets(fake)[0]["headers"]
		self.assertEqual(headers["maxauth"], base64.b64encode(b"WILSON:s3cret").decode("ascii"))
		self.assertNotIn("apikey", headers)

	def test_ping_reads_one_asset(self):
		fake = FakeMaximo().on("mxapiasset", ok(collection([asset()])))
		self.assertEqual(len(client(fake).ping()), 1)

	def test_find_one_returns_inline_attributes(self):
		fake = FakeMaximo().on("mxapiasset", ok(collection([asset("PUMP-101")])))
		record = client(fake).find_one("mxapiasset", 'assetnum="PUMP-101"')
		self.assertEqual(record["assetnum"], "PUMP-101")
		self.assertEqual(record["description"], "Centrifugal pump")

	def test_find_one_follows_a_bare_href(self):
		href_only = {"member": [{"href": "https://maximo.example.com/maximo/oslc/os/mxapiasset/_xyz"}]}
		full = {"assetnum": "PUMP-101", "description": "Centrifugal pump"}

		def answer(request):
			if request["path"].endswith("/_xyz"):
				return ok(full)
			return ok(href_only)

		fake = FakeMaximo().on("mxapiasset", answer)
		record = client(fake).find_one("mxapiasset", 'assetnum="PUMP-101"')
		self.assertEqual(record["assetnum"], "PUMP-101")
		self.assertEqual(len(gets(fake)), 2)

	def test_followed_href_asks_for_lean_json(self):
		fake = FakeMaximo().on("/_xyz", ok({"assetnum": "PUMP-101"}))
		client(fake).follow_href("https://maximo.example.com/maximo/oslc/os/mxapiasset/_xyz")
		self.assertEqual(gets(fake)[0]["query"]["lean"], "1")

	def test_followed_href_stays_on_the_configured_origin(self):
		# Maximo's public URI can name another host or plain HTTP; the credentials go only to
		# the configured HTTPS server.
		for href in (
			"http://maximo.example.com/maximo/oslc/os/mxapiasset/_xyz",
			"https://elsewhere.example.net:9443/maximo/oslc/os/mxapiasset/_xyz",
		):
			fake = FakeMaximo().on("/_xyz", ok({"assetnum": "PUMP-101"}))
			client(fake).follow_href(href)
			url = gets(fake)[0]["url"]
			self.assertTrue(url.startswith("https://maximo.example.com/maximo/oslc/os/mxapiasset/_xyz?"), url)

	def test_relative_href_resolves_under_the_context_root(self):
		fake = FakeMaximo().on("/_xyz", ok({"assetnum": "PUMP-101"}))
		client(fake).follow_href("oslc/os/mxapiasset/_xyz")
		self.assertTrue(
			gets(fake)[0]["url"].startswith("https://maximo.example.com/maximo/oslc/os/mxapiasset/_xyz?")
		)

	def test_missing_ca_bundle_is_a_maximo_error(self):
		with self.assertRaises(MaximoError):
			MaximoClient(
				Connection(base_url="https://maximo.example.com/maximo", cafile="/nonexistent/ca.pem")
			)

	def test_find_one_missing_is_none(self):
		self.assertIsNone(client(FakeMaximo()).find_one("mxapiasset", 'assetnum="NOPE"'))


class TestErrors(unittest.TestCase):
	def test_http_error_status(self):
		fake = FakeMaximo().on("mxapiasset", Response(503, {}, b""))
		with self.assertRaises(MaximoError) as ctx:
			client(fake).find("mxapiasset")
		self.assertTrue(ctx.exception.transient)

	def test_client_error_status_is_not_transient(self):
		fake = FakeMaximo().on("mxapiasset", Response(400, {}, b'{"message": "bad query"}'))
		with self.assertRaises(MaximoError) as ctx:
			client(fake).find("mxapiasset")
		self.assertFalse(ctx.exception.transient)
		self.assertIn("bad query", str(ctx.exception))

	def test_network_failure_is_transient(self):
		def boom(*args):
			raise OSError("connection refused")

		with self.assertRaises(MaximoError) as ctx:
			client(boom).find("mxapiasset")
		self.assertTrue(ctx.exception.transient)

	def test_non_json_answer_fails(self):
		fake = FakeMaximo().on("mxapiasset", Response(200, {}, b"<html>"))
		with self.assertRaises(MaximoError):
			client(fake).find("mxapiasset")

	def test_oslc_error_document_message(self):
		fake = FakeMaximo().on(
			"mxapiasset",
			Response(400, {}, b'{"oslc:Error": {"message": "BMXAA2516E attribute not found"}}'),
		)
		with self.assertRaises(MaximoError) as ctx:
			client(fake).find("mxapiasset")
		self.assertIn("BMXAA2516E", str(ctx.exception))


if __name__ == "__main__":
	unittest.main()
