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

"""Emerson-free client for Acumatica ERP's contract-based REST API, standard library only.

Written from Acumatica's public Integration Development Guide: every endpoint is addressed
as `{instance}/entity/{Endpoint}/{Version}/{Entity}` — for example
`https://host/MyInstance/entity/Default/26.200.001/StockItem` — and answers OData-style
queries (`$filter`, `$select`, `$expand`, `$top`, `$skip`, `$orderby`). The same contract
answers `PUT`/`PATCH` writes and entity actions, but this client only reads: writes to an
Acumatica instance are a separate decision that goes through FoaMES's write gate.

Authentication is OAuth 2.0 with the Resource Owner Password Credentials flow: a POST to
`{instance}/identity/connect/token` with `grant_type=password`, the registered client
application's `client_id`/`client_secret` and the Acumatica user's name and password. The
access token is a bearer token for the API calls; Acumatica states its lifetime in
`expires_in`, and the client refreshes a minute early and once more after a 401.

Entity fields come back wrapped — `"WarehouseID": {"value": "MAIN"}` — so `unwrap` turns a
row into plain Python values. Expanded children (`$expand=Operations`) arrive as arrays of
wrapped rows and are unwrapped the same way.

The HTTP call goes through a transport function, so tests can run without an Acumatica
instance.
"""

from __future__ import annotations

import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

DEFAULT_ENDPOINT = "Default"
DEFAULT_VERSION = "26.200.001"


@dataclass
class Response:
	status: int
	headers: dict
	body: bytes = b""

	def json(self):
		return json.loads(self.body.decode("utf-8")) if self.body else None


class AcumaticaError(Exception):
	"""Acumatica answered with an error, or could not be reached.

	`transient` is True when trying again later may succeed (server errors, throttling,
	timeouts, network failures). A rejected login, a bad contract version or a missing entity
	is not transient: it needs a person to fix the connection or the reference.
	"""

	def __init__(self, message, status=None, transient=False):
		super().__init__(message)
		self.status = status
		self.transient = transient


TRANSIENT_STATUSES = {408, 429, 500, 502, 503, 504}
TOKEN_FIELDS = ("access_token", "accessToken", "token", "id_token")


def urllib_transport(cafile: str | None = None):
	"""Default transport: urllib over TLS with the host's CA store, or a given CA file."""
	context = ssl.create_default_context(cafile=cafile) if cafile else ssl.create_default_context()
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
	"""Where and how to reach one Acumatica instance."""

	instance_url: str  # https://<host>/<instance>; the tenant or company goes in `company`
	client_id: str = ""
	client_secret: str = ""
	username: str = ""
	password: str = ""
	api_endpoint: str = DEFAULT_ENDPOINT  # contract endpoint, for example Default or MANUFACTURING
	api_version: str = DEFAULT_VERSION  # contract version, for example 26.200.001
	company: str = ""  # tenant, when the instance hosts more than one
	scope: str = ""  # optional OAuth scope the client application was granted
	timeout: float = 30.0
	cafile: str | None = None


class RestClient:
	def __init__(self, connection: Connection, transport=None):
		self.connection = connection
		self.transport = transport or urllib_transport(connection.cafile)
		self._token: tuple[str, float] | None = None

	# URLs

	def base(self) -> str:
		return self.connection.instance_url.strip().rstrip("/")

	def entity_url(self, entity: str, endpoint: str | None = None, version: str | None = None) -> str:
		"""`{instance}/entity/{endpoint}/{version}/{Entity}` for the entity collection."""
		endpoint = endpoint or self.connection.api_endpoint or DEFAULT_ENDPOINT
		version = version or self.connection.api_version or DEFAULT_VERSION
		return f"{self.base()}/entity/{endpoint}/{version}/{entity.lstrip('/')}"

	# Authentication

	def token_url(self) -> str:
		return f"{self.base()}/identity/connect/token"

	def access_token(self) -> str:
		if self._token and self._token[1] > time.time() + 60:
			return self._token[0]
		c = self.connection
		form = {
			"grant_type": "password",
			"client_id": c.client_id,
			"client_secret": c.client_secret,
			"username": c.username,
			"password": c.password,
		}
		if c.scope:
			form["scope"] = c.scope
		body = urllib.parse.urlencode(form).encode()
		response = self.send(
			"POST",
			self.token_url(),
			{"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
			body,
		)
		if response.status != 200:
			raise error_from_response(response, "Acumatica token request failed")
		data = response.json()
		token = token_from(data)
		if not token:
			raise AcumaticaError("Acumatica token response carries no access token", status=response.status)
		expires_in = 3600
		if isinstance(data, dict) and data.get("expires_in"):
			try:
				expires_in = max(60, int(data["expires_in"]))
			except (TypeError, ValueError):
				pass
		self._token = (token, time.time() + expires_in)
		return token

	def headers(self) -> dict:
		return {"Accept": "application/json", "Authorization": "Bearer " + self.access_token()}

	# Requests

	def send(self, method: str, url: str, headers: dict, body: bytes | None = None) -> Response:
		"""One HTTP call. Transport failures become transient errors; every call this client
		makes is a read or the token fetch, so a lost response cannot have changed anything."""
		try:
			return self.transport(method, url, headers, body, self.connection.timeout)
		except OSError as e:
			raise AcumaticaError(f"Could not reach Acumatica: {e}", transient=True)

	def get(self, path: str, query: dict | None = None, _retried: bool = False):
		"""GET an API path. Returns the decoded JSON, or None when Acumatica answers 404. A 401
		gets one fresh token and one retry before it is reported."""
		url = path
		if query:
			url += "?" + urllib.parse.urlencode(
				{k: v for k, v in query.items() if v is not None}, quote_via=urllib.parse.quote
			)
		response = self.send("GET", url, self.headers())
		if response.status == 401 and not _retried:
			self._token = None
			return self.get(path, query, _retried=True)
		if response.status == 404:
			return None
		if response.status >= 400:
			raise error_from_response(response)
		return response.json()

	# Endpoints

	def entity(
		self,
		entity: str,
		endpoint: str | None = None,
		version: str | None = None,
		odata_filter: str | None = None,
		select: str | list | None = None,
		expand: str | list | None = None,
		top: int | None = None,
		skip: int | None = None,
		orderby: str | None = None,
	):
		"""Rows of one contract entity. `odata_filter` is an OData `$filter` expression; the
		others map to the same-named parameters. Returns the decoded list (or the single dict
		for a `$filter` that matches a keyed GET Acumatica answers with)."""
		query = {
			"$filter": odata_filter,
			"$select": _selection(select),
			"$expand": _selection(expand),
			"$top": top,
			"$skip": skip,
			"$orderby": orderby,
			"company": self.connection.company or None,
		}
		return self.get(self.entity_url(entity, endpoint, version), query)

	def entity_by_keys(
		self,
		entity: str,
		keys: dict,
		endpoint: str | None = None,
		version: str | None = None,
		expand: str | list | None = None,
		extra_filter: str | None = None,
	):
		"""The rows of `entity` whose key fields equal `keys` (`{field: value}`), unwrapped.
		`extra_filter` is an OData expression ANDed into the key clauses."""
		clauses = [f"{field} eq {odata_quote(value)}" for field, value in keys.items()]
		if extra_filter:
			clauses.append(f"({extra_filter})")
		rows = self.entity(
			entity,
			endpoint=endpoint,
			version=version,
			expand=expand,
			odata_filter=" and ".join(clauses) if clauses else None,
		)
		return [unwrap(row) for row in _rows(rows)]

	def swagger(self, endpoint: str | None = None, version: str | None = None) -> dict | None:
		"""The OpenAPI 3.0 schema of the contract endpoint — a cheap connectivity check that
		proves the address, version and credentials without guessing at an entity name."""
		endpoint = endpoint or self.connection.api_endpoint or DEFAULT_ENDPOINT
		version = version or self.connection.api_version or DEFAULT_VERSION
		url = (
			f"{self.base()}/entity/{endpoint}/{version}/swagger.json"
			f"?company={urllib.parse.quote(self.connection.company or '')}"
		)
		return self.get(url)


def _selection(value) -> str | None:
	"""A `$select`/`$expand` value: None omits it, a list joins with commas."""
	if value is None:
		return None
	if isinstance(value, (list, tuple)):
		return ",".join(str(v) for v in value)
	return str(value)


def _rows(data) -> list:
	"""The row list out of an entity answer: a JSON array, or `{"value": [...]}`."""
	if isinstance(data, list):
		return data
	if isinstance(data, dict):
		value = data.get("value")
		if isinstance(value, list):
			return value
		return [data]
	return []


def unwrap(value):
	"""A field's real value: Acumatica wraps scalars as `{"value": x}`; children that are
	themselves entities unwrap the same way, recursively."""
	if isinstance(value, dict):
		if set(value.keys()) == {"value"}:
			return unwrap(value["value"])
		return {key: unwrap(item) for key, item in value.items()}
	if isinstance(value, list):
		return [unwrap(item) for item in value]
	return value


def field_value(row: dict, field: str, default=None):
	"""One unwrapped field out of a raw (still-wrapped) entity row."""
	if not isinstance(row, dict):
		return default
	return unwrap(row.get(field, default))


def odata_quote(value) -> str:
	"""An OData string literal: single quotes, inner quotes doubled."""
	return "'" + str(value).replace("'", "''") + "'"


def token_from(data) -> str | None:
	if not isinstance(data, dict):
		return None
	for key in TOKEN_FIELDS:
		value = data.get(key)
		if isinstance(value, str) and value.strip():
			return value.strip()
	return None


def error_from_response(response: Response, prefix: str = "Acumatica rejected the request") -> AcumaticaError:
	"""Turn an HTTP error into an AcumaticaError. OAuth errors carry `error`/`error_description`."""
	status = response.status
	message = ""
	try:
		data = response.json()
		if isinstance(data, dict):
			for key in ("error_description", "error", "message", "Message", "title"):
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
	return AcumaticaError(text, status=status, transient=transient)
