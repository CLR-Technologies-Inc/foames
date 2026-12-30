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

"""An in-memory stand-in for an Odoo database's JSON-2 API, for tests.

`FakeOdoo` answers `POST /json/2/{model}/{method}` for the read methods (`search_read`,
`read`, `search`) from scripted records: `models` maps a model name to `{id: record}`.
Domains evaluate the common operators (`=`, `!=`, `>`, `<`, `>=`, `<=`, `like`,
`ilike`, `in`, `not in`); `offset`, `limit` and `order` are honoured. Write methods are
refused, matching the client's read-only surface.
"""

from __future__ import annotations

import json
import re
import urllib.parse

from foames.foames_adapters.odoo.rest import Response

WRITE_METHODS = {"create", "write", "unlink"}


class FakeOdoo:
	def __init__(self, models=None, next_id=1000):
		# models: {model_name: {record_id: {field: value}}}
		self.models = {
			model: {int(rid): dict(record) for rid, record in records.items()}
			for model, records in (models or {}).items()
		}
		self.next_id = next_id
		self.requests = []  # (method, url, headers, body)

	# skipcq: PY-R1000 - the transport entry point; the work lives in the helpers below
	def __call__(self, method, url, headers, body, timeout):
		self.requests.append((method, url, headers, body))
		return self._answer(method, url, body)

	def _answer(self, method, url, body):
		route = self._route(method, url)
		if route is None:
			return self._error(404, "not found")
		model, api_method = route
		if api_method in WRITE_METHODS:
			return self._error(403, f"{api_method} is not allowed")
		records = self.models.get(model)
		if records is None:
			return self._error(404, f"Model {model} not found")
		handler = {
			"search_read": self._search_read,
			"search": self._search,
			"read": self._read,
		}.get(api_method)
		if handler is None:
			return self._error(404, f"Unknown method {api_method}")
		params = json.loads(body.decode() or "{}") if body else {}
		return handler(records, params)

	@staticmethod
	def _route(method, url):
		if method != "POST":
			return None
		match = re.search(r"/json/2/([^/]+)/([^/?]+)", urllib.parse.urlparse(url).path)
		return match.groups() if match else None

	@staticmethod
	def _error(status, message):
		return Response(status, {}, json.dumps({"message": message}).encode())

	def _search(self, records, params):
		ids = [
			rid
			for rid, record in records.items()
			if self._matches({"id": rid, **record}, params.get("domain", []))
		]
		limit = params.get("limit")
		return Response(200, {}, json.dumps(ids[: int(limit)] if limit else ids).encode())

	@staticmethod
	def _read(records, params):
		ids = params.get("ids", [])
		fields = params.get("fields") or None
		out = []
		for rid in ids:
			record = records.get(int(rid))
			if record is None:
				continue
			out.append({"id": int(rid), **{k: v for k, v in record.items() if fields is None or k in fields}})
		return Response(200, {}, json.dumps(out).encode())

	def _search_read(self, records, params):
		matched = [
			(rid, record)
			for rid, record in records.items()
			# Odoo domains can filter on `id`; the scripted records keep it as their key.
			if self._matches({"id": rid, **record}, params.get("domain", []))
		]
		offset = int(params.get("offset") or 0)
		limit = params.get("limit")
		order = params.get("order")
		if order:
			# "name asc, id desc" style; the fake sorts on the first clause only.
			first = order.split(",")[0].strip().split()
			field_name, direction = first[0], (first[1] if len(first) > 1 else "asc")
			matched.sort(
				key=lambda pair: (pair[1].get(field_name) is None, pair[1].get(field_name)),
				reverse=direction == "desc",
			)
		matched = matched[offset:]
		if limit:
			matched = matched[: int(limit)]
		fields = params.get("fields") or None
		out = [
			{"id": rid, **{k: v for k, v in record.items() if fields is None or k in fields}}
			for rid, record in matched
		]
		return Response(200, {}, json.dumps(out).encode())

	def _matches(self, record: dict, domain: list) -> bool:
		for clause in domain or []:
			if not isinstance(clause, (list, tuple)) or len(clause) != 3:
				continue
			field_name, operator, expected = clause
			actual = record.get(field_name)
			if not self._compare(actual, operator, expected):
				return False
		return True

	@staticmethod
	def _compare(actual, operator: str, expected) -> bool:
		if operator in ("=", "=="):
			return _eq(actual, expected)
		if operator in ("!=", "<>"):
			return not _eq(actual, expected)
		if operator in (">", "<", ">=", "<="):
			try:
				a, e = float(actual), float(expected)
			except (TypeError, ValueError):
				return False
			return {">": a > e, "<": a < e, ">=": a >= e, "<=": a <= e}[operator]
		if operator in ("like", "ilike", "=like", "=ilike"):
			pattern = str(expected).replace("%", ".*").replace("_", ".")
			flags = re.IGNORECASE if "ilike" in operator else 0
			return re.search(pattern, str(actual or ""), flags) is not None
		if operator == "in":
			return actual in (expected if isinstance(expected, list) else [expected])
		if operator == "not in":
			return actual not in (expected if isinstance(expected, list) else [expected])
		# Unknown operators the fake cannot evaluate match everything.
		return True


def _eq(actual, expected) -> bool:
	"""Odoo `=` on a many2one field accepts the id or the `[id, name]` pair."""
	if isinstance(actual, (list, tuple)) and actual and isinstance(actual[0], (list, tuple)):
		actual = actual[0][0]
	elif isinstance(actual, (list, tuple)) and len(actual) == 2 and isinstance(actual[1], str):
		actual = actual[0]
	try:
		return int(actual) == int(expected)
	except (TypeError, ValueError):
		return str(actual) == str(expected)
