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

"""A scripted stand-in for Onshape's HTTP API, used by the tests. No network, no credentials."""

from __future__ import annotations

from urllib.parse import urlsplit


class FakeOnshape:
	"""Answers GET requests from a route table; records every call for assertions."""

	def __init__(self, routes: dict | None = None):
		# routes: {"GET /api/documents/d1": payload-or-(status, payload, headers)}
		self.routes = routes or {}
		self.calls: list[dict] = []

	def add(self, method: str, path: str, payload, status: int = 200, headers: dict | None = None):
		self.routes[f"{method} {path}"] = (status, payload, headers or {})

	def document(self, did: str, name: str = "Widget", workspace: str = "w1", version: str = "v1"):
		self.add(
			"GET",
			"/api/documents/" + did,
			{
				"id": did,
				"name": name,
				"defaultWorkspace": {"id": workspace, "name": "Main"},
				"version": {"id": version, "name": "V1"},
			},
		)
		return self

	@staticmethod
	def _key(method: str, url: str) -> str:
		path = urlsplit(url).path
		return f"{method} {path}"

	def __call__(self, method: str, url: str, headers: dict, body, timeout: float):
		self.calls.append({"method": method, "url": url, "headers": dict(headers), "timeout": timeout})
		entry = self.routes.get(self._key(method, url))
		if entry is None:
			# Try the path without query already handled; report a 404 JSON error.
			return 404, {}, {"message": "Not found: " + url}
		status, payload, headers = entry
		return status, headers, payload
