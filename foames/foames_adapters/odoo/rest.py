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

"""A client for Odoo's External JSON-2 API (Odoo 19+), standard library only.

Written from Odoo's public developer documentation: every call is a POST to
`{instance}/json/2/{model}/{method}` with an `Authorization: bearer <api key>` header, an
optional `X-Odoo-Database` header naming the database, and a JSON body whose keys are the
method's parameters — for example `search_read` takes `domain`, `fields`, `offset`,
`limit` and `order`, `read` takes `ids` and `fields`. Errors come back as a JSON object
with `name`/`message`/`arguments`.

Odoo 19 caps API-key lifetimes and exposes the external API on paid plans only; XML-RPC
and JSON-RPC are removed in Odoo 22, so this client speaks JSON-2 only. It performs reads
(`search_read`, `read`, `search`) — writes (`create`, `write`, `unlink`) exist on the same
surface but are a separate, gated decision and are not implemented here.

The HTTP call goes through a transport function, so tests can run without an Odoo
database.
"""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass
class Response:
	status: int
	headers: dict
	body: bytes = b""

	def json(self):
		return json.loads(self.body.decode("utf-8")) if self.body else None


class OdooError(Exception):
	"""Odoo answered with an error, or could not be reached.

	`transient` is True when trying again later may succeed (server errors, throttling,
	timeouts, network failures). A rejected API key, a missing database or a missing model
	is not transient: it needs a person to fix the connection or the reference.
	"""

	def __init__(self, message, status=None, transient=False):
		super().__init__(message)
		self.status = status
		self.transient = transient


TRANSIENT_STATUSES = {408, 429, 500, 502, 503, 504}
USER_AGENT = "foames/1.0 (+https://github.com/CLR-Technologies-Inc/foames)"


def urllib_transport(cafile: str | None = None):
	"""Default transport: urllib over TLS with the host's CA store, or a given CA file."""
	try:
		context = ssl.create_default_context(cafile=cafile) if cafile else ssl.create_default_context()
	except OSError as e:
		raise OdooError(f"Could not load the CA bundle: {e}")
	opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context))

	def send(method: str, url: str, headers: dict, body: bytes | None, timeout: float) -> Response:
		request = urllib.request.Request(url, data=body, headers=headers, method=method)
		try:
			with opener.open(request, timeout=timeout) as response:
				return Response(response.status, dict(response.headers.items()), response.read())
		except urllib.error.HTTPError as e:
			return Response(e.code, dict(e.headers.items()) if e.headers else {}, e.read() or b"")

	return send


@dataclass
class Connection:
	"""Where and how to reach one Odoo database."""

	instance_url: str  # https://<host>[:port]; /json/2 is appended
	database: str = ""  # Odoo database name, sent as X-Odoo-Database
	api_key: str = ""  # bearer API key of the integration user
	timeout: float = 30.0
	cafile: str | None = None


class RestClient:
	def __init__(self, connection: Connection, transport=None):
		self.connection = connection
		self.transport = transport or urllib_transport(connection.cafile)

	# URLs and headers

	def base(self) -> str:
		return self.connection.instance_url.strip().rstrip("/")

	def url(self, model: str, method: str) -> str:
		return f"{self.base()}/json/2/{model}/{method}"

	def headers(self) -> dict:
		headers = {
			"Accept": "application/json",
			"Content-Type": "application/json; charset=utf-8",
			"Authorization": "bearer " + self.connection.api_key,
			"User-Agent": USER_AGENT,
		}
		if self.connection.database:
			headers["X-Odoo-Database"] = self.connection.database
		return headers

	# Requests

	def send(self, method: str, url: str, headers: dict, body: bytes | None = None) -> Response:
		"""One HTTP call. Transport failures become transient errors; every call this client
		makes is a read, so a lost response cannot have changed anything in Odoo."""
		try:
			return self.transport(method, url, headers, body, self.connection.timeout)
		except OSError as e:
			raise OdooError(f"Could not reach Odoo: {e}", transient=True)

	def call(self, model: str, method: str, params: dict | None = None):
		"""POST `/json/2/{model}/{method}`. `params` is the JSON body; Odoo answers the method's
		result directly (a list of ids, a record dict, a count, ...)."""
		response = self.send(
			"POST",
			self.url(model, method),
			self.headers(),
			json.dumps(params or {}).encode(),
		)
		if response.status >= 400:
			raise error_from_response(response)
		return response.json()

	# Read methods — the only ones this client exposes.

	def search_read(
		self,
		model: str,
		domain: list | None = None,
		fields: list | None = None,
		offset: int = 0,
		limit: int | None = None,
		order: str | None = None,
	):
		"""Records matching an Odoo domain, projected to `fields`."""
		params = {
			"domain": domain or [],
			"fields": fields or [],
			"offset": offset,
			"limit": limit,
			"order": order,
		}
		params = {k: v for k, v in params.items() if v not in (None, "", [])}
		data = self.call(model, "search_read", params)
		return data if isinstance(data, list) else []

	def read(self, model: str, ids: list, fields: list | None = None):
		"""Full records by id."""
		params = {"ids": ids, "fields": fields or []}
		params = {k: v for k, v in params.items() if v not in (None, "", [])}
		data = self.call(model, "read", params)
		return data if isinstance(data, list) else []

	def search(self, model: str, domain: list | None = None, limit: int | None = None):
		"""Record ids matching a domain."""
		params = {"domain": domain or [], "limit": limit}
		params = {k: v for k, v in params.items() if v not in (None, "", [])}
		data = self.call(model, "search", params)
		return data if isinstance(data, list) else []


def error_from_response(response: Response, prefix: str = "Odoo rejected the request") -> OdooError:
	"""Turn an HTTP error into an OdooError. Odoo errors carry `message` and `name`."""
	status = response.status
	message = ""
	try:
		data = response.json()
		if isinstance(data, dict):
			for key in ("message", "name", "error", "error_description", "title"):
				if data.get(key):
					message = str(data[key])
					break
		elif isinstance(data, str) and data.strip():
			message = data.strip()
		elif data is not None:
			message = str(data)
	except (ValueError, AttributeError):
		pass
	if not message and response.body:
		message = response.body[:300].decode("utf-8", "replace").strip()
	text = f"{prefix} (HTTP {status})"
	if message:
		text += f": {message}"
	transient = status in TRANSIENT_STATUSES
	return OdooError(text, status=status, transient=transient)
