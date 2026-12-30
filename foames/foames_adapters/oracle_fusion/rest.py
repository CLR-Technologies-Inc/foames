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

"""Client for Oracle Fusion Cloud SCM's REST resources, standard library only.

Written from Oracle's public Fusion SCM REST API reference shape and the endpoint
structure Oracle publishes in its own UPL-licensed `fusion-scm-nodes` samples: every
resource is a GET on `{instance}/fscmRestApi/resources/{version}/{resource}` — for
example `.../resources/11.13.18.05/workOrders`. Queries use `q` finder expressions
(`Field="value"` clauses joined by `and`), `fields`, `expand`, `onlyData=true` and
`limit`/`offset` paging; answers are `{"items": [...], "count": n, "hasMore": bool}`.

Fusion also accepts POST/PATCH writes on the same resources; this client only reads —
writes to a Fusion instance are a separate, gated decision.

Authentication is the site's choice of two documented modes: OAuth 2.0 client
credentials against the pod's IDCS token endpoint (`{token_url}`, a bearer token with
`expires_in` caching and one retry after a 401), or HTTP Basic with the integration
user's name and password when the pod's security policy allows it.

The HTTP call goes through a transport function, so tests can run without a Fusion pod.
"""

from __future__ import annotations

import base64
import time
import urllib.parse
from dataclasses import dataclass

from foames.foames_adapters.rest_transport import HttpResponse as Response
from foames.foames_adapters.rest_transport import error_detail, urllib_transport

DEFAULT_VERSION = "11.13.18.05"
AUTH_OAUTH2 = "oauth2"
AUTH_BASIC = "basic"
TRANSIENT_STATUSES = {408, 429, 500, 502, 503, 504}
TOKEN_FIELDS = ("access_token", "accessToken", "token", "id_token")


class FusionError(Exception):
	"""Fusion answered with an error, or could not be reached.

	`transient` is True when trying again later may succeed (server errors, throttling,
	timeouts, network failures). A rejected credential, a missing resource or a bad
	finder is not transient: it needs a person to fix the connection or the reference.
	"""

	def __init__(self, message, status=None, transient=False):
		super().__init__(message)
		self.status = status
		self.transient = transient


def default_transport(cafile: str | None = None):
	"""The shared urllib transport, with a bad CA bundle reported as a FusionError."""
	try:
		return urllib_transport(cafile)
	except OSError as e:
		raise FusionError(f"Could not load the CA bundle: {e}")


@dataclass
class Connection:
	"""Where and how to reach one Fusion Cloud SCM pod."""

	instance_url: str  # https://<pod>.fa.<region>.oraclecloud.com — the REST base
	api_version: str = DEFAULT_VERSION  # REST resource version, for example 11.13.18.05
	auth_method: str = AUTH_OAUTH2  # AUTH_OAUTH2 or AUTH_BASIC
	client_id: str = ""  # OAuth2 client application ID (oauth2 only)
	client_secret: str = ""  # OAuth2 client secret, a Password field value (oauth2 only)
	token_url: str = (
		""  # IDCS token endpoint, for example https://idcs-xxx.identity.oraclecloud.com/oauth2/v1/token
	)
	scope: str = ""  # optional OAuth scope the client application was granted
	username: str = ""  # integration user (basic auth, or unused under oauth2)
	password: str = ""  # integration user's password (basic auth only)
	timeout: float = 30.0
	cafile: str | None = None


class RestClient:
	def __init__(self, connection: Connection, transport=None):
		self.connection = connection
		self.transport = transport or default_transport(connection.cafile)
		self._token: tuple[str, float] | None = None

	# URLs and headers

	def base(self) -> str:
		return self.connection.instance_url.strip().rstrip("/")

	def resource_url(self, resource: str) -> str:
		version = self.connection.api_version.strip() or DEFAULT_VERSION
		return f"{self.base()}/fscmRestApi/resources/{version}/{resource.lstrip('/')}"

	def access_token(self) -> str:
		"""The bearer token for oauth2 connections; Basic connections do not call this."""
		c = self.connection
		if c.auth_method != AUTH_OAUTH2:
			raise FusionError("This connection does not use OAuth 2.0")
		if self._token and self._token[1] > time.time() + 60:
			return self._token[0]
		if not c.token_url.strip():
			raise FusionError("Set the OAuth token URL (the pod's IDCS /oauth2/v1/token endpoint)")
		form = {
			"grant_type": "client_credentials",
			"client_id": c.client_id,
			"client_secret": c.client_secret,
		}
		if c.scope:
			form["scope"] = c.scope
		response = self.send(
			"POST",
			c.token_url.strip(),
			{"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
			urllib.parse.urlencode(form).encode(),
		)
		if response.status != 200:
			raise error_from_response(response, "Fusion token request failed")
		data = response.json()
		token = token_from(data)
		if not token:
			raise FusionError("Fusion token response carries no access token", status=response.status)
		expires_in = 3600
		if isinstance(data, dict) and data.get("expires_in"):
			try:
				expires_in = max(60, int(data["expires_in"]))
			except (TypeError, ValueError):
				pass
		self._token = (token, time.time() + expires_in)
		return token

	def headers(self) -> dict:
		c = self.connection
		headers = {"Accept": "application/json"}
		if c.auth_method == AUTH_BASIC:
			credentials = base64.b64encode(f"{c.username}:{c.password}".encode()).decode()
			headers["Authorization"] = "Basic " + credentials
		else:
			headers["Authorization"] = "Bearer " + self.access_token()
		return headers

	# Requests

	def send(self, method: str, url: str, headers: dict, body: bytes | None = None) -> Response:
		"""One HTTP call. Transport failures become transient errors; every call this client
		makes is a read or the token fetch, so a lost response cannot have changed anything."""
		try:
			return self.transport(method, url, headers, body, self.connection.timeout)
		except OSError as e:
			raise FusionError(f"Could not reach Fusion: {e}", transient=True)

	def get(self, url: str, query: dict | None = None, _retried: bool = False):
		"""GET a Fusion URL and return the decoded JSON. A 404 is an error, not an empty
		answer: Fusion returns 200 with an empty `items` list for no match, so a 404 means
		the resource path itself is wrong. A 401 drops the cached token and retries once;
		a second 401 is reported."""
		full = url
		if query:
			full += "?" + urllib.parse.urlencode(
				{k: v for k, v in query.items() if v is not None}, quote_via=urllib.parse.quote
			)
		response = self.send("GET", full, self.headers())
		if response.status == 401 and not _retried and self.connection.auth_method == AUTH_OAUTH2:
			self._token = None
			return self.get(url, query, _retried=True)
		if response.status >= 300:
			raise error_from_response(response)
		return response.json()

	# Resources

	def _page(
		self,
		resource: str,
		query: str | None = None,
		fields: list | None = None,
		expand: str | None = None,
		limit: int | None = None,
		offset: int = 0,
	) -> tuple[list, bool]:
		"""One page of `resource` rows matching a `q` finder expression, as `(rows, has_more)`.
		Always asks for `onlyData=true`, so rows are plain field values."""
		params = {
			"onlyData": "true",
			"q": query,
			"fields": ",".join(fields) if fields else None,
			"expand": expand,
			"limit": limit,
			"offset": offset or None,
		}
		data = self.get(self.resource_url(resource), params)
		if data is None:
			return [], False
		items = data.get("items") if isinstance(data, dict) else data
		rows = items if isinstance(items, list) else []
		has_more = bool(data.get("hasMore")) if isinstance(data, dict) else False
		return rows, has_more

	def find(
		self,
		resource: str,
		query: str | None = None,
		fields: list | None = None,
		expand: str | None = None,
		limit: int | None = None,
		offset: int = 0,
	) -> list:
		"""One page of `resource` rows matching a `q` finder expression."""
		return self._page(resource, query, fields, expand, limit, offset)[0]

	def collection(
		self,
		resource: str,
		query: str | None = None,
		fields: list | None = None,
		expand: str | None = None,
		limit: int = 100,
		page_size: int = 100,
	) -> list:
		"""Every row `find` would page through, up to `limit`. Fusion pages with
		`offset`/`limit` and reports `hasMore`; this walks the pages and stops at the cap."""
		rows: list = []
		offset = 0
		while len(rows) < limit:
			want = min(page_size, limit - len(rows))
			page, has_more = self._page(
				resource,
				query=query,
				fields=fields,
				expand=expand,
				limit=want,
				offset=offset,
			)
			if not page:
				break
			rows.extend(page)
			offset += len(page)
			# The pod may answer with fewer rows than asked for and still report hasMore,
			# so only hasMore (or an empty page) ends the walk.
			if not has_more:
				break
		return rows[:limit]

	def matches(self, resource: str, query: str | None = None) -> list:
		"""Up to two rows matching `query`: enough to tell no match, one match and more than
		one apart, even when the pod shortens a page and reports hasMore."""
		return self.collection(resource, query=query, limit=2, page_size=2)


def q_clause(field: str, value) -> str:
	"""One `q` finder clause: `Field="value"`, inner double quotes escaped."""
	text = str(value).replace('"', '\\"')
	return f'{field}="{text}"'


def token_from(data) -> str | None:
	if not isinstance(data, dict):
		return None
	for key in TOKEN_FIELDS:
		value = data.get(key)
		if isinstance(value, str) and value.strip():
			return value.strip()
	return None


def error_from_response(response: Response, prefix: str = "Fusion rejected the request") -> FusionError:
	"""Turn an HTTP error into a FusionError. Fusion error bodies carry `title`/`detail`
	(oauth style) or resource-specific messages."""
	status = response.status
	try:
		message = error_detail(response.json(), ("title", "detail", "message", "error_description", "error"))
	except (ValueError, AttributeError):
		message = ""
	if not message and response.body:
		message = response.body[:300].decode("utf-8", "replace").strip()
	text = f"{prefix} (HTTP {status})"
	if message:
		text += f": {message}"
	transient = status in TRANSIENT_STATUSES
	return FusionError(text, status=status, transient=transient)
