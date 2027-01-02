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

"""Where the tools run: a live FoaMES site over MCP, or a recording of one.

`McpSite` speaks the site's MCP endpoint (Streamable HTTP, one JSON-RPC message per POST) with an
API key or a desk login. `Recorder` wraps a live site and keeps every answer, so a run can be
replayed later without the site. `ReplaySite` answers from such a recording: the same tool with the
same arguments gets the recorded answer, and any other call gets a tool error that lists the
arguments that were recorded for that tool.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from foames_agent_stacks.http import Client, HttpError, check_credentialed_url

MCP_PATH = "/api/method/foames.foames_mcp.api.mcp"
PROTOCOL_VERSION = "2025-06-18"
RECORDING_FORMAT = "foames-agent-stacks-recording/1"
CSRF = re.compile(r"""csrf_token\s*[=:]\s*["']([A-Za-z0-9]+)["']""")


class SiteError(Exception):
	"""The site could not be reached or answered with a protocol error."""


def canonical(name: str, arguments: dict | None) -> str:
	"""One key per tool call: the tool name and its arguments in a stable JSON form."""
	return name + " " + json.dumps(arguments or {}, sort_keys=True, separators=(",", ":"))


class Site:
	kind = "site"

	def initialize(self) -> dict:
		raise NotImplementedError

	def list_tools(self) -> list[dict]:
		raise NotImplementedError

	def call_tool(self, name: str, arguments: dict, idempotent: bool = True) -> dict:
		"""`idempotent=False` (a write) keeps the client from resending after an unclear failure."""
		raise NotImplementedError


class McpSite(Site):
	"""A FoaMES site. Authenticate with `api_key` + `api_secret`, or with a desk `login` (user,
	password), which is what the public demo's shared account offers."""

	kind = "live"

	def __init__(
		self,
		url: str,
		api_key: str | None = None,
		api_secret: str | None = None,
		login: tuple[str, str] | None = None,
		client: Client | None = None,
		path: str = MCP_PATH,
		site_name: str | None = None,
	):
		self.base = check_credentialed_url(url).rstrip("/")
		self.endpoint = self.base + path
		self.client = client or Client(cookies=login is not None)
		# Frappe picks the site from the Host header; a container address names none, so a caller on
		# the demo's internal network names the site instead.
		self.site_headers = {"X-Frappe-Site-Name": site_name} if site_name else {}
		self.headers: dict[str, str] = {"MCP-Protocol-Version": PROTOCOL_VERSION, **self.site_headers}
		self._next_id = 0
		if api_key and api_secret:
			self.headers["Authorization"] = f"token {api_key}:{api_secret}"
		elif login:
			self._login(*login)
		else:
			raise SiteError("give an API key and secret, or a login")

	def _login(self, user: str, password: str) -> None:
		try:
			self.client.request(
				"POST",
				self.base + "/api/method/login",
				headers=self.site_headers,
				form={"usr": user, "pwd": password},
			)
			_, _, page = self.client.request(
				"GET", self.base + "/app", headers={"Accept": "text/html", **self.site_headers}
			)
		except HttpError as e:
			raise SiteError(f"login failed: HTTP {e.status}") from None
		match = CSRF.search(page.decode("utf-8", "replace"))
		if match:
			# A desk session must send its CSRF token with every POST.
			self.headers["X-Frappe-CSRF-Token"] = match.group(1)

	def _rpc(self, method: str, params: dict | None = None, notify: bool = False, idempotent: bool = True):
		message: dict = {"jsonrpc": "2.0", "method": method}
		if params is not None:
			message["params"] = params
		if not notify:
			self._next_id += 1
			message["id"] = self._next_id
		try:
			answer = self.client.json(
				"POST", self.endpoint, headers=self.headers, json_body=message, idempotent=idempotent
			)
		except HttpError as e:
			raise SiteError(f"{method}: HTTP {e.status}: {e.body[:300]}") from None
		if notify:
			return None
		if not isinstance(answer, dict):
			raise SiteError(f"{method}: the site sent no JSON-RPC response")
		if "error" in answer:
			error = answer["error"]
			text = error.get("message", error) if isinstance(error, dict) else error
			raise SiteError(f"{method}: {str(text)[:300]}")
		if "result" not in answer:
			raise SiteError(f"{method}: the response has neither a result nor an error")
		result = answer["result"]
		if result is not None and not isinstance(result, dict):
			raise SiteError(f"{method}: expected an object as the result, got {type(result).__name__}")
		return result

	def initialize(self) -> dict:
		result = self._rpc(
			"initialize",
			{
				"protocolVersion": PROTOCOL_VERSION,
				"capabilities": {},
				"clientInfo": {"name": "foames-agent-stacks", "version": "0.1.0"},
			},
		)
		self._rpc("notifications/initialized", notify=True)
		return result or {}

	def list_tools(self) -> list[dict]:
		tools: list[dict] = []
		cursor = None
		while True:
			result = self._rpc("tools/list", {"cursor": cursor} if cursor else {}) or {}
			page = result.get("tools")
			if not isinstance(page, list) or not all(isinstance(t, dict) and t.get("name") for t in page):
				raise SiteError("tools/list: the result holds no list of named tools")
			tools += page
			cursor = result.get("nextCursor")
			if not cursor:
				return tools

	def call_tool(self, name: str, arguments: dict, idempotent: bool = True) -> dict:
		return self._rpc("tools/call", {"name": name, "arguments": arguments}, idempotent=idempotent) or {}


class Recorder(Site):
	"""A live site whose answers are kept for replay."""

	def __init__(self, site: Site, source: str = ""):
		self.site = site
		self.kind = site.kind
		self.recording: dict = {"format": RECORDING_FORMAT, "source": source, "calls": {}}

	def initialize(self) -> dict:
		result = self.site.initialize()
		self.recording["initialize"] = result
		return result

	def list_tools(self) -> list[dict]:
		tools = self.site.list_tools()
		self.recording["tools"] = tools
		return tools

	def call_tool(self, name: str, arguments: dict, idempotent: bool = True) -> dict:
		result = self.site.call_tool(name, arguments, idempotent=idempotent)
		# The first answer stays: ground truth is read first, and a replay must see what scored the run.
		self.recording["calls"].setdefault(canonical(name, arguments), result)
		return result

	def save(self, path: Path) -> None:
		path.parent.mkdir(parents=True, exist_ok=True)
		path.write_text(json.dumps(self.recording, indent=1, sort_keys=True) + "\n", encoding="utf-8")


class ReplaySite(Site):
	"""Answers from a recording. A call that was not recorded gets a tool error."""

	kind = "replay"

	def __init__(self, recording: dict):
		if recording.get("format") != RECORDING_FORMAT:
			raise SiteError(f"not a recording in format {RECORDING_FORMAT}")
		self.recording = recording
		self.misses: list[str] = []

	@classmethod
	def load(cls, path: Path) -> ReplaySite:
		return cls(json.loads(path.read_text(encoding="utf-8")))

	def initialize(self) -> dict:
		return self.recording.get("initialize") or {}

	def list_tools(self) -> list[dict]:
		return self.recording.get("tools") or []

	def call_tool(self, name: str, arguments: dict, idempotent: bool = True) -> dict:
		key = canonical(name, arguments)
		calls = self.recording.get("calls") or {}
		if key in calls:
			return calls[key]
		self.misses.append(key)
		recorded = [k[len(name) + 1 :] for k in calls if k.split(" ", 1)[0] == name]
		hint = (
			"Recorded arguments for this tool: " + "; ".join(recorded[:8])
			if recorded
			else "No call to this tool was recorded."
		)
		return {
			"content": [{"type": "text", "text": f"This replay has no answer for {key}. {hint}"}],
			"isError": True,
		}
