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

"""An in-memory stand-in for a Fusion pod's HTTP surface, for tests.

`FakeFusion` answers the OAuth token endpoint and resource GETs from scripted data.
Resources are stored as `{resource: [row, ...]}` plain dicts (Fusion `onlyData=true`
answers are unwrapped field values). `q` supports the `Field="value"` equality clauses
`entities.EntitySpec.query_for` produces, joined by `and`; `limit` and `offset` page
the result; `fields` projects it. Write verbs are refused, matching the client's
read-only surface.
"""

from __future__ import annotations

import json
import re
import urllib.parse

from foames.foames_adapters.oracle_fusion.rest import Response

Q_CLAUSE = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)\s*=\s*"((?:[^"\\]|\\.)*)"')


def unescape(text: str) -> str:
	return text.replace('\\"', '"').replace("\\\\", "\\")


class FakeFusion:
	"""Scripted Fusion: `resources` maps a resource name to a list of row dicts."""

	def __init__(self, resources=None, token="test-token", expires_in=3600, status=200, page_cap=None):
		self.resources = {name.lower(): list(rows) for name, rows in (resources or {}).items()}
		# The most rows one page answers, whatever `limit` asks for: Fusion may override the
		# requested page size and report hasMore.
		self.page_cap = page_cap
		self.token = token
		self.expires_in = expires_in
		self.status = status
		self.requests = []  # (method, url, headers, body)
		self.tokens_issued = 0

	def __call__(self, method, url, headers, body, timeout):
		self.requests.append((method, url, headers, body))
		parsed = urllib.parse.urlparse(url)
		if method != "GET":
			if parsed.path.endswith("/oauth2/v1/token") and method == "POST":
				return self._token()
			return Response(405, {}, json.dumps({"title": "Method Not Allowed"}).encode())
		if parsed.path.endswith("/oauth2/v1/token"):
			return Response(405, {}, json.dumps({"title": "Method Not Allowed"}).encode())
		match = re.search(r"/fscmRestApi/resources/[^/]+/(.+?)/?$", parsed.path)
		if match:
			return self._route(match.group(1), parsed.query)
		return Response(404, {}, json.dumps({"title": "Not Found"}).encode())

	def _route(self, tail: str, query: str):
		"""Route a resource tail: `itemsV2`, or a child path like
		`workOrders/{WorkOrderId}/child/WorkOrderOperation`."""
		segments = [part for part in tail.split("/") if part]
		if "child" in segments:
			at = segments.index("child")
			parent_id = segments[at - 1] if at else ""
			child = segments[at + 1].lower() if at + 1 < len(segments) else ""
			return self._child(segments[0].lower(), parent_id, child, query)
		return self._resource(segments[0].lower() if segments else "", query)

	def _child(self, parent_resource: str, parent_id: str, child: str, query: str):
		"""A child collection under one parent record. Child rows that carry an
		`*Id` field must carry the parent's id in one of them (for example
		`WorkOrderId`); rows without id fields are not linkage-checked."""
		parents = self.resources.get(parent_resource, [])
		parent = next(
			(row for row in parents if any(str(value) == parent_id for value in row.values())),
			None,
		)
		if parent is None:
			return Response(404, {}, json.dumps({"title": "Parent not found"}).encode())
		rows = self.resources.get(child)
		if rows is None:
			return Response(404, {}, json.dumps({"title": "Resource not found"}).encode())
		linked = [
			row
			for row in rows
			if not any(key.endswith("Id") for key in row)
			or any(str(value) == parent_id for key, value in row.items() if key.endswith("Id"))
		]
		return self._page(linked, query)

	def _token(self):
		self.tokens_issued += 1
		if self.status != 200:
			return Response(self.status, {}, json.dumps({"error": "invalid_client"}).encode())
		return Response(
			200,
			{},
			json.dumps(
				{"access_token": self.token, "token_type": "Bearer", "expires_in": self.expires_in}
			).encode(),
		)

	def _resource(self, resource: str, query: str):
		rows = self.resources.get(resource.lower())
		if rows is None:
			return Response(404, {}, json.dumps({"title": "Resource not found"}).encode())
		return self._page(rows, query)

	def _page(self, rows: list, query: str):
		params = urllib.parse.parse_qs(query)
		q = params.get("q", [""])[0]
		matched = [row for row in rows if self._matches(row, q)]
		offset = int(params.get("offset", ["0"])[0] or 0)
		limit = params.get("limit", [None])[0]
		page = matched[offset:]
		if limit:
			page = page[: int(limit)]
		if self.page_cap:
			page = page[: self.page_cap]
		has_more = offset + len(page) < len(matched)
		fields = params.get("fields", [None])[0]
		if fields:
			wanted = {name.strip() for name in fields.split(",") if name.strip()}
			page = [{k: v for k, v in row.items() if k in wanted} for row in page]
		envelope = {
			"items": page,
			"count": len(matched),
			"hasMore": has_more,
			"links": [],
		}
		return Response(200, {}, json.dumps(envelope).encode())

	@staticmethod
	def _matches(row: dict, query: str) -> bool:
		if not query:
			return True
		for clause in query.split(" and "):
			match = Q_CLAUSE.search(clause)
			if not match:
				# Clauses the fake cannot evaluate (parenthesised extra_q) match everything.
				continue
			field_name, expected = match.groups()
			actual = row.get(field_name)
			if str(actual) != unescape(expected):
				return False
		return True
