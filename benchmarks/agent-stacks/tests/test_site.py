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

"""The MCP client against a stand-in FoaMES endpoint, the desk login, and record then replay."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from foames_agent_stacks.http import Client
from foames_agent_stacks.site import MCP_PATH, McpSite, Recorder, ReplaySite, SiteError, canonical

from tests.fake_server import FakeServer

TOOL = {
	"name": "foames_get_machine",
	"inputSchema": {"type": "object"},
	"annotations": {"readOnlyHint": True},
}


def rpc(result, id_=1):
	return {"jsonrpc": "2.0", "id": id_, "result": result}


class Mcp(unittest.TestCase):
	def routes(self):
		return {
			("POST", MCP_PATH): [
				rpc(
					{
						"protocolVersion": "2025-06-18",
						"serverInfo": {"name": "foames", "version": "0.3.0"},
						"instructions": "Suggest, never act.",
					}
				),
				(202, b"", {}),
				rpc({"tools": [TOOL], "nextCursor": "2"}),
				rpc({"tools": [{**TOOL, "name": "foames_list_machines"}]}),
				rpc({"content": [{"type": "text", "text": '{"status": "Running"}'}], "isError": False}),
			]
		}

	def test_token_session(self):
		with FakeServer(self.routes()) as server:
			site = McpSite(server.url, api_key="k", api_secret="s", client=Client(timeout=5, retries=0))
			recorder = Recorder(site, source="test")
			self.assertEqual(recorder.initialize()["instructions"], "Suggest, never act.")
			self.assertEqual(
				[t["name"] for t in recorder.list_tools()], ["foames_get_machine", "foames_list_machines"]
			)
			result = recorder.call_tool("foames_get_machine", {"machine": "M-1"})
			self.assertFalse(result["isError"])
			bodies = server.bodies(MCP_PATH)
			self.assertEqual(bodies[0]["method"], "initialize")
			self.assertEqual(bodies[1], {"jsonrpc": "2.0", "method": "notifications/initialized"})
			self.assertEqual(bodies[3]["params"], {"cursor": "2"})
			self.assertEqual(
				bodies[4]["params"], {"name": "foames_get_machine", "arguments": {"machine": "M-1"}}
			)
			self.assertEqual(server.requests[0]["headers"]["Authorization"], "token k:s")
			with tempfile.TemporaryDirectory() as tmp:
				path = Path(tmp) / "recording.json"
				recorder.save(path)
				replay = ReplaySite.load(path)
			self.assertEqual(replay.initialize()["serverInfo"]["version"], "0.3.0")
			self.assertEqual(len(replay.list_tools()), 2)
			self.assertEqual(replay.call_tool("foames_get_machine", {"machine": "M-1"}), result)
			miss = replay.call_tool("foames_get_machine", {"machine": "M-2"})
			self.assertTrue(miss["isError"])
			self.assertIn('{"machine":"M-1"}', miss["content"][0]["text"])
			self.assertEqual(replay.misses, [canonical("foames_get_machine", {"machine": "M-2"})])

	def test_desk_login_sends_csrf(self):
		routes = {
			("POST", "/api/method/login"): [
				(200, {"message": "Logged In"}, {"Set-Cookie": "sid=abc; Path=/"})
			],
			("GET", "/app"): [
				(200, b'<script>frappe.csrf_token = "f00dbeef";</script>', {"Content-Type": "text/html"})
			],
			("POST", MCP_PATH): [rpc({"tools": []})],
		}
		with FakeServer(routes) as server:
			site = McpSite(
				server.url, login=("demo", "demo"), client=Client(timeout=5, retries=0, cookies=True)
			)
			site.list_tools()
			login = server.requests[0]
			self.assertEqual(login["body"], "usr=demo&pwd=demo")
			mcp = server.requests[-1]
			self.assertEqual(mcp["headers"].get("X-Frappe-Csrf-Token"), "f00dbeef")
			self.assertIn("sid=abc", mcp["headers"].get("Cookie", ""))

	def test_protocol_error_and_no_credentials(self):
		routes = {
			("POST", MCP_PATH): [{"jsonrpc": "2.0", "id": 1, "error": {"code": -32601, "message": "nope"}}]
		}
		with FakeServer(routes) as server:
			site = McpSite(server.url, api_key="k", api_secret="s", client=Client(timeout=5, retries=0))
			with self.assertRaises(SiteError):
				site.list_tools()
			with self.assertRaises(SiteError):
				McpSite(server.url)
		with self.assertRaises(ValueError):
			McpSite("file:///etc/passwd", api_key="k", api_secret="s")

	def test_replay_rejects_other_files(self):
		with self.assertRaises(SiteError):
			ReplaySite(json.loads('{"format": "something-else"}'))


if __name__ == "__main__":
	unittest.main()
