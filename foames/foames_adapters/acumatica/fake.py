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

"""An in-memory stand-in for an Acumatica instance's HTTP surface, for tests.

`FakeAcumatica` answers the token endpoint and contract entity GETs from scripted data.
Rows are stored already wrapped the way Acumatica returns them (`{"Field": {"value": x}}`);
use `field()` to wrap a plain value. `$filter` supports the `Field eq 'value'` clauses
`entities.build_filter` produces, joined by `and`; `$top`/`$skip` page the result.
"""

from __future__ import annotations

import json
import re
import urllib.parse

from foames.foames_adapters.acumatica.rest import Response


def field(value):
	"""One wrapped Acumatica field: `{"value": x}`."""
	return {"value": value}


def row(**fields):
	"""One wrapped entity row from plain field values."""
	return {name: field(value) for name, value in fields.items()}


EQ_CLAUSE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s+eq\s+'((?:[^']|'')*)'")


class FakeAcumatica:
	"""Scripted Acumatica: `entities` maps `(endpoint, entity)` to a list of wrapped rows."""

	def __init__(self, entities=None, token="test-token", expires_in=3600, status=200):
		self.entities = {
			(ep.lower(), name.lower()): list(rows) for (ep, name), rows in (entities or {}).items()
		}
		self.token = token
		self.expires_in = expires_in
		self.status = status
		self.requests = []  # (method, url, headers, body)
		self.tokens_issued = 0

	def __call__(self, method, url, headers, body, timeout):
		self.requests.append((method, url, headers, body))
		parsed = urllib.parse.urlparse(url)
		if parsed.path.endswith("/identity/connect/token"):
			return self._token()
		if parsed.path.endswith("/swagger.json"):
			return Response(200, {}, json.dumps({"openapi": "3.0.0"}).encode())
		match = re.search(r"/entity/([^/]+)/([^/]+)/([^/?]+)", parsed.path)
		if match and method == "GET":
			endpoint, _version, entity = match.groups()
			return self._entity(endpoint, entity, parsed.query)
		return Response(404, {}, b'{"message": "not found"}')

	def _token(self):
		self.tokens_issued += 1
		if self.status != 200:
			return Response(self.status, {}, json.dumps({"error": "invalid_grant"}).encode())
		return Response(
			200,
			{},
			json.dumps(
				{"access_token": self.token, "token_type": "Bearer", "expires_in": self.expires_in}
			).encode(),
		)

	def _entity(self, endpoint: str, entity: str, query: str):
		params = urllib.parse.parse_qs(query)
		rows = self.entities.get((endpoint.lower(), entity.lower()))
		if rows is None:
			# Tests rarely need two endpoints with the same entity name; fall back to a
			# case-insensitive match on the entity name across endpoints.
			for (_ep, name), value in self.entities.items():
				if name.lower() == entity.lower():
					rows = value
					break
		if rows is None:
			return Response(404, {}, b'{"message": "Entity not found"}')
		filtered = [r for r in rows if self._matches(r, params.get("$filter", [""])[0])]
		top = params.get("$top", [None])[0]
		skip = params.get("$skip", [None])[0]
		if skip:
			filtered = filtered[int(skip) :]
		if top:
			filtered = filtered[: int(top)]
		return Response(200, {}, json.dumps(filtered).encode())

	@staticmethod
	def _matches(record: dict, filter_expr: str) -> bool:
		if not filter_expr:
			return True
		clauses = [c for c in filter_expr.split(" and ") if c.strip()]
		for clause in clauses:
			match = EQ_CLAUSE.search(clause)
			if not match:
				# Parenthesised extra filters the fake cannot evaluate match everything.
				continue
			field_name, expected = match.groups()
			actual = record.get(field_name)
			if isinstance(actual, dict) and set(actual) == {"value"}:
				actual = actual["value"]
			if str(actual) != expected.replace("''", "'"):
				return False
		return True
