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

"""The Fiix client against the scripted fake: request shape, signing, paging and error
classification. No Fiix tenant needed."""

import hashlib
import hmac
import unittest

from foames.foames_adapters.fiix.client import Connection, FiixClient, FiixError, Response
from foames.foames_adapters.fiix.fake import FakeFiix, asset, find_by_id_response, find_response, ok

SECRET = "s3cr3t"


def client(fake=None, **kwargs):
	connection = Connection(
		base_url=kwargs.pop("base_url", "https://acme.macmms.com"),
		app_key="macmmsackp-app",
		access_key="macmmsaakp-access",
		secret_key=SECRET,
		**kwargs,
	)
	return FiixClient(connection, transport=fake or FakeFiix())


def posts(fake):
	return [r for r in fake.requests if r["method"] == "POST"]


class TestRequestShape(unittest.TestCase):
	def test_find_request_body_and_query(self):
		fake = FakeFiix().on("FindRequest/Asset", ok(find_response([asset()])))
		rows = client(fake).find("Asset", fields="id, strName", max_objects=5)
		self.assertEqual(len(rows), 1)
		self.assertEqual(rows[0]["strName"], "Compressor-101")
		request = posts(fake)[0]
		body = request["body"]
		self.assertEqual(body["_maCn"], "FindRequest")
		self.assertEqual(body["className"], "Asset")
		self.assertEqual(body["fields"], "id, strName")
		self.assertEqual(body["maxObjects"], 5)
		self.assertIn("requestId", body)
		self.assertIn("requestSentUnixTime", body)
		self.assertIn("clientVersion", body)
		query = request["query"]
		self.assertEqual(query["action"], "FindRequest")
		self.assertEqual(query["service"], "cmms")
		self.assertEqual(query["appKey"], "macmmsackp-app")
		self.assertEqual(query["accessKey"], "macmmsaakp-access")
		self.assertEqual(query["signatureMethod"], "HmacSHA256")
		self.assertEqual(query["signatureVersion"], "1")
		self.assertTrue(query["timestamp"].isdigit())

	def test_authorization_is_hmac_of_the_url_minus_scheme(self):
		fake = FakeFiix().on("FindRequest", ok(find_response([])))
		client(fake).find("Asset")
		request = posts(fake)[0]
		message = request["url"].split("://", 1)[1]
		expected = hmac.new(SECRET.encode(), message.encode(), hashlib.sha256).hexdigest()
		self.assertEqual(request["headers"]["Authorization"], expected)
		self.assertEqual(request["headers"]["Content-Type"], "text/plain")

	def test_find_by_id(self):
		fake = FakeFiix().on("FindByIdRequest", ok(find_by_id_response(asset(7))))
		row = client(fake).find_by_id("Asset", 7, fields="id, strName")
		self.assertEqual(row["id"], 7)
		body = posts(fake)[0]["body"]
		self.assertEqual(body["_maCn"], "FindByIdRequest")
		self.assertEqual(body["id"], 7)
		self.assertEqual(posts(fake)[0]["query"]["action"], "FindByIdRequest")

	def test_find_by_id_missing_is_none(self):
		self.assertIsNone(client(FakeFiix()).find_by_id("Asset", 404))

	def test_paging_is_clamped(self):
		fake = FakeFiix().on("FindRequest", ok(find_response([])))
		client(fake).find("Asset", start_index=-3, max_objects=10**9)
		body = posts(fake)[0]["body"]
		self.assertEqual(body["startIndex"], 0)
		self.assertEqual(body["maxObjects"], 1000)

	def test_filters_pass_through(self):
		fake = FakeFiix().on("FindRequest", ok(find_response([])))
		filters = [{"ql": "intAssetLocationID = ?", "parameters": [408608]}]
		client(fake).find("Asset", filters=filters)
		self.assertEqual(posts(fake)[0]["body"]["filters"], filters)

	def test_ping_reads_one_asset(self):
		fake = FakeFiix().on("FindRequest/Asset", ok(find_response([asset()])))
		self.assertEqual(len(client(fake).ping()), 1)

	def test_base_url_trailing_slash(self):
		c = client(FakeFiix(), base_url="https://acme.macmms.com/")
		url, _ = c.api_url("FindRequest")
		self.assertTrue(url.startswith("https://acme.macmms.com/api/?"))


class TestErrors(unittest.TestCase):
	def test_error_object_in_a_200_answer(self):
		fake = FakeFiix().on(
			"FindRequest",
			ok(
				{
					"_maCn": "FindResponse",
					"error": {"leg": "SERVER_REQUEST_PROCESS", "code": 5001, "message": "bad filter"},
				}
			),
		)
		with self.assertRaises(FiixError) as ctx:
			client(fake).find("Asset")
		self.assertFalse(ctx.exception.transient)
		self.assertIn("bad filter", str(ctx.exception))
		self.assertEqual(ctx.exception.code, 5001)

	def test_http_error_status(self):
		fake = FakeFiix().on("FindRequest", Response(503, {}, b""))
		with self.assertRaises(FiixError) as ctx:
			client(fake).find("Asset")
		self.assertTrue(ctx.exception.transient)

	def test_client_error_status_is_not_transient(self):
		fake = FakeFiix().on("FindRequest", Response(400, {}, b'{"message": "nope"}'))
		with self.assertRaises(FiixError) as ctx:
			client(fake).find("Asset")
		self.assertFalse(ctx.exception.transient)

	def test_network_failure_is_transient(self):
		def boom(*args):
			raise OSError("connection refused")

		with self.assertRaises(FiixError) as ctx:
			client(boom).find("Asset")
		self.assertTrue(ctx.exception.transient)

	def test_non_json_answer_fails(self):
		fake = FakeFiix().on("FindRequest", Response(200, {}, b"<html>"))
		with self.assertRaises(FiixError):
			client(fake).find("Asset")

	def test_request_ids_do_not_repeat(self):
		fake = FakeFiix().on("FindRequest", ok(find_response([])))
		c = client(fake)
		c.find("Asset")
		c.find("Asset")
		ids = [posts(fake)[i]["body"]["requestId"] for i in range(2)]
		self.assertNotEqual(ids[0], ids[1])


if __name__ == "__main__":
	unittest.main()
