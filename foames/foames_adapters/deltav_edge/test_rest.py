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

"""The DeltaV Edge REST client against the scripted fake: auth, URL building, paging and
error classification. No Edge node needed."""

import unittest

from foames.foames_adapters.deltav_edge.fake import FakeEdge, entity, ok
from foames.foames_adapters.deltav_edge.rest import (
	AUTH_DIRECTORY,
	AUTH_PROFILE,
	Connection,
	EdgeError,
	RestClient,
	Response,
	token_from,
)


def client(fake=None, **kwargs):
	connection = Connection(edge_url="https://edge.example.com", username="op", password="s3cret", **kwargs)
	return RestClient(connection, transport=fake or FakeEdge())


def requests_of(fake, method, fragment=None):
	return [
		r
		for r in fake.requests
		if r["method"] == method and (fragment is None or fragment in r["path"])
	]


class TestAuth(unittest.TestCase):
	def test_token_fetch_sends_form_credentials(self):
		fake = FakeEdge()
		client(fake).access_token()
		posts = requests_of(fake, "POST", "GetAuthToken")
		self.assertEqual(len(posts), 1)
		self.assertIn("Login/GetAuthToken/profile", posts[0]["path"])
		self.assertEqual(posts[0]["body"]["username"], ["op"])
		self.assertEqual(posts[0]["body"]["password"], ["s3cret"])

	def test_active_directory_uses_its_endpoint(self):
		fake = FakeEdge()
		client(fake, auth_method=AUTH_DIRECTORY).access_token()
		self.assertIn("activedirectory", requests_of(fake, "POST", "GetAuthToken")[0]["path"])

	def test_token_is_cached(self):
		fake = FakeEdge()
		c = client(fake)
		c.get("graph", {"path": "SYS/AREA"})
		c.get("history", {"path": "SYS/AREA/M/PV.CV"})
		self.assertEqual(len(requests_of(fake, "POST", "GetAuthToken")), 1)

	def test_token_spellings(self):
		self.assertEqual(token_from({"access_token": "a"}), "a")
		self.assertEqual(token_from({"accessToken": "b"}), "b")
		self.assertEqual(token_from({"token": "c"}), "c")
		self.assertEqual(token_from("raw-token"), "raw-token")
		self.assertIsNone(token_from({"other": 1}))
		self.assertIsNone(token_from(None))

	def test_token_without_token_fails(self):
		fake = FakeEdge().on("POST", "GetAuthToken", ok({"unexpected": True}))
		with self.assertRaises(EdgeError):
			client(fake).access_token()

	def test_edge_url_normalisation(self):
		for url, expected in (
			("https://edge.example.com", "https://edge.example.com/edge/api/v1"),
			("https://edge.example.com/", "https://edge.example.com/edge/api/v1"),
			("https://edge.example.com/edge", "https://edge.example.com/edge/api/v1"),
		):
			self.assertEqual(RestClient(Connection(edge_url=url)).api_base(), expected)


class TestGraph(unittest.TestCase):
	def test_by_entity_id(self):
		fake = FakeEdge().on("GET", "/graph/", ok(entity(entity_id="42")))
		result = client(fake).graph(entity_id="42", properties=1, relationships=["Parents", "Children"])
		self.assertEqual(result["id"], "42")
		get = requests_of(fake, "GET", "/graph/42")[0]
		self.assertEqual(get["query"]["p"], "1")
		self.assertEqual(get["query"]["r"], "Parents,Children")

	def test_by_path(self):
		fake = FakeEdge().on("GET", "/graph", ok(entity()))
		client(fake).graph(path="SYS/AREA/MOD", properties=["name", "type"])
		get = requests_of(fake, "GET", "/graph")[0]
		self.assertEqual(get["query"]["path"], "SYS/AREA/MOD")
		self.assertEqual(get["query"]["p"], "name,type")

	def test_missing_entity_is_none(self):
		self.assertIsNone(client(FakeEdge()).graph(entity_id="999"))

	def test_needs_a_target(self):
		with self.assertRaises(EdgeError):
			client(FakeEdge()).graph()


class TestHistory(unittest.TestCase):
	def test_by_id_uses_p_field(self):
		fake = FakeEdge().on("GET", "/history/", ok([{"t": 1, "v": 2.5}]))
		client(fake).history("777", field="CV", start_time="2026-01-01T00:00:00Z", end_time="2026-01-02T00:00:00Z")
		get = requests_of(fake, "GET", "/history/777")[0]
		self.assertEqual(get["query"]["p"], "CV")
		self.assertEqual(get["query"]["StartTime"], "2026-01-01T00:00:00Z")
		self.assertEqual(get["query"]["EndTime"], "2026-01-02T00:00:00Z")

	def test_by_path_uses_dot_field(self):
		fake = FakeEdge().on("GET", "/history", ok([{"t": 1}]))
		client(fake).history("SYS/AREA/MOD/PID1/PV", field="CV", aggregation="Average", interval=60)
		get = requests_of(fake, "GET", "/history")[0]
		self.assertEqual(get["query"]["path"], "SYS/AREA/MOD/PID1/PV.CV")
		self.assertEqual(get["query"]["Aggregation"], "Average")
		self.assertEqual(get["query"]["Interval"], "60")

	def test_unknown_aggregation_rejected(self):
		with self.assertRaises(EdgeError):
			client(FakeEdge()).history("123", aggregation="Median")


class TestFeeds(unittest.TestCase):
	def test_alarms_paging_and_filters(self):
		fake = FakeEdge().on("GET", "/ae", ok({"alarms": []}))
		client(fake).alarms(
			start_time="2026-01-01T00:00:00Z",
			end_time="2026-01-02T00:00:00Z",
			page_size=5000,
			page=2,
			filters={"Level": "Critical,Warning"},
		)
		get = requests_of(fake, "GET", "/ae")[0]
		self.assertEqual(get["query"]["PS"], "5000")
		self.assertEqual(get["query"]["PN"], "2")
		self.assertEqual(get["query"]["Level"], "Critical,Warning")

	def test_page_size_is_clamped(self):
		fake = FakeEdge().on("GET", "/ae", ok({}))
		client(fake).alarms(page_size=10**9)
		self.assertEqual(requests_of(fake, "GET", "/ae")[0]["query"]["PS"], "10000")

	def test_batch_events_endpoint(self):
		fake = FakeEdge().on("GET", "/batchevent", ok({"events": []}))
		client(fake).batch_events(page=3)
		self.assertIn("/batchevent", requests_of(fake, "GET")[0]["path"])


class TestErrors(unittest.TestCase):
	def test_server_error_is_transient(self):
		fake = FakeEdge().on("GET", "/graph", Response(503, {}, b""))
		with self.assertRaises(EdgeError) as ctx:
			client(fake).graph(entity_id="1")
		self.assertTrue(ctx.exception.transient)

	def test_client_error_is_not_transient(self):
		fake = FakeEdge().on("GET", "/graph", Response(400, {}, b'{"message": "bad path"}'))
		with self.assertRaises(EdgeError) as ctx:
			client(fake).graph(path="SYS/NOPE")
		self.assertFalse(ctx.exception.transient)
		self.assertIn("bad path", str(ctx.exception))

	def test_unauthorized_retries_once_with_fresh_token(self):
		fake = FakeEdge()
		fake.on("GET", "/graph", Response(401, {}, b""), once=True)
		fake.on("GET", "/graph", ok(entity()))
		result = client(fake).graph(entity_id="5")
		self.assertEqual(result["id"], "5")
		self.assertEqual(len(requests_of(fake, "POST", "GetAuthToken")), 2)
		self.assertEqual(len(requests_of(fake, "GET", "/graph")), 2)

	def test_persistent_unauthorized_fails(self):
		fake = FakeEdge().on("GET", "/graph", Response(401, {}, b""))
		with self.assertRaises(EdgeError):
			client(fake).graph(entity_id="5")
		self.assertEqual(len(requests_of(fake, "GET", "/graph")), 2)

	def test_network_failure_is_transient(self):
		def boom(*args):
			raise OSError("connection refused")

		with self.assertRaises(EdgeError) as ctx:
			client(boom).graph(entity_id="1")
		self.assertTrue(ctx.exception.transient)

	def test_token_request_failure_surfaces(self):
		fake = FakeEdge().on("POST", "GetAuthToken", Response(401, {}, b"no"))
		with self.assertRaises(EdgeError):
			client(fake).graph(entity_id="1")


if __name__ == "__main__":
	unittest.main()
