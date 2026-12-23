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

"""A small REST client for the DeltaV Edge Environment API, using only the standard library.

Written from Emerson's published DeltaV Edge developer guide (the `deltav-edge` repository,
`developer-guide/rest-api/`): every data endpoint is read-only and sits under
`https://{edge}/edge/api/v1/`:

- `graph/{entity_id}` or `graph?path={system}/{path}` — the control hierarchy: entities
  (control modules, function blocks, parameters, areas, equipment and unit modules, batch
  operations, phases, steps), their properties (`p=`) and relationships (`r=`). `p=1`/`r=1`
  ask for everything.
- `history/{param_id}?p={field}` or `history?path={system}/{path}.{field}` — cached parameter
  values, with `StartTime`, `EndTime`, `Aggregation` and `Interval`.
- `ae` — cached alarms and events, paged with `PS` (page size) and `PN` (page number), with
  `StartTime`/`EndTime` and any property as a filter (for example `Level=Critical,Warning`).
- `batchevent` — cached batch events, paged the same way.

Authentication is a bearer token from `Login/GetAuthToken/profile` (a DeltaV Edge profile
user) or `Login/GetAuthToken/activedirectory` (an Active Directory user): a POST with the
username and password as form fields. Tokens expire (24 hours by default); the client fetches
a new one on demand and once more after a 401.

The HTTP call itself goes through a transport function, so tests can run without an Edge node.
"""

from __future__ import annotations

import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

API_VERSION = "v1"
AUTH_PROFILE = "Profile"
AUTH_DIRECTORY = "Active Directory"
AUTH_PATHS = {
	AUTH_PROFILE: "Login/GetAuthToken/profile",
	AUTH_DIRECTORY: "Login/GetAuthToken/activedirectory",
}
# Aggregation functions the history endpoint accepts (Emerson's published list).
AGGREGATIONS = (
	"Interpolative",
	"Average",
	"TimeAverage",
	"Total",
	"Minimum",
	"Maximum",
	"MinimumActualTime",
	"MaximumActualTime",
	"Range",
	"Count",
	"Start",
	"End",
)
MAX_PAGE_SIZE = 10000
TOKEN_FIELDS = ("access_token", "accessToken", "token", "Token", "id_token", "jwt", "bearer")


@dataclass
class Response:
	status: int
	headers: dict
	body: bytes = b""

	def json(self):
		return json.loads(self.body.decode("utf-8")) if self.body else None


class EdgeError(Exception):
	"""DeltaV Edge answered with an error, or could not be reached.

	`transient` is True when trying again later may succeed (server errors, throttling, timeouts,
	network failures). A rejected login or a missing entity is not transient: it needs a person
	to fix the credentials or the reference.
	"""

	def __init__(self, message, status=None, transient=False):
		super().__init__(message)
		self.status = status
		self.transient = transient


TRANSIENT_STATUSES = {408, 429, 500, 502, 503, 504}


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
	"""Where and how to reach one DeltaV Edge node."""

	edge_url: str  # https://<edge host or address>; /edge/api/v1 is appended
	auth_method: str = AUTH_PROFILE
	username: str = ""
	password: str = ""
	timeout: float = 30.0
	cafile: str | None = None


class RestClient:
	def __init__(self, connection: Connection, transport=None):
		self.connection = connection
		self.transport = transport or urllib_transport(connection.cafile)
		self._token: tuple[str, float] | None = None

	# URLs

	def api_base(self) -> str:
		"""`<edge>/edge/api/v1`, tolerating an edge_url that already ends in `/edge`."""
		base = self.connection.edge_url.strip().rstrip("/")
		if base.endswith("/edge"):
			base = base[: -len("/edge")]
		return f"{base}/edge/api/{API_VERSION}"

	def url(self, path: str, query: dict | None = None) -> str:
		url = self.api_base() + "/" + path.lstrip("/")
		if query:
			url += "?" + urllib.parse.urlencode(
				{k: v for k, v in query.items() if v is not None}, quote_via=urllib.parse.quote
			)
		return url

	# Authentication

	def access_token(self) -> str:
		if self._token and self._token[1] > time.time() + 60:
			return self._token[0]
		c = self.connection
		endpoint = AUTH_PATHS.get(c.auth_method or AUTH_PROFILE, AUTH_PATHS[AUTH_PROFILE])
		body = urllib.parse.urlencode({"username": c.username, "password": c.password}).encode()
		response = self.send(
			"POST",
			self.url(endpoint),
			{"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
			body,
		)
		if response.status != 200:
			raise error_from_response(response, "DeltaV Edge token request failed")
		token = token_from(response.json())
		if not token:
			raise EdgeError(
				"DeltaV Edge token response carries no access token", status=response.status
			)
		# The Edge issues tokens without a stated lifetime in the body; the documented default is
		# 24 hours, so refresh well before that.
		self._token = (token, time.time() + 23 * 3600)
		return token

	def headers(self) -> dict:
		return {"Accept": "application/json", "Authorization": "Bearer " + self.access_token()}

	# Requests

	def send(self, method: str, url: str, headers: dict, body: bytes | None = None) -> Response:
		"""One HTTP call. Transport failures become transient errors; every call here is a read or
		the token fetch, so a lost response cannot have changed anything on the Edge."""
		try:
			return self.transport(method, url, headers, body, self.connection.timeout)
		except OSError as e:
			raise EdgeError(f"Could not reach DeltaV Edge: {e}", transient=True)

	def get(self, path: str, query: dict | None = None, _retried: bool = False):
		"""GET an API path. Returns the decoded JSON, or None when Edge answers 404. A 401 gets one
		fresh token and one retry before it is reported."""
		response = self.send("GET", self.url(path, query), self.headers())
		if response.status == 401 and not _retried:
			self._token = None
			return self.get(path, query, _retried=True)
		if response.status == 404:
			return None
		if response.status >= 400:
			raise error_from_response(response)
		return response.json()

	# Endpoints

	def graph(
		self,
		entity_id: str | None = None,
		path: str | None = None,
		properties: str | list | None = None,
		relationships: str | list | None = None,
	):
		"""The control hierarchy: one entity by id or by `{system}/{path}`, with optional property
		(`p=`) and relationship (`r=`) selections. `1`/`True` selects everything."""
		if not entity_id and not path:
			raise EdgeError("graph needs an entity_id or a path")
		query = {"p": _selection(properties), "r": _selection(relationships)}
		if entity_id:
			return self.get(f"graph/{urllib.parse.quote(str(entity_id), safe='')}", query)
		return self.get("graph", {**query, "path": path})

	def history(
		self,
		target: str,
		field: str | None = None,
		start_time: str | None = None,
		end_time: str | None = None,
		aggregation: str | None = None,
		interval: int | None = None,
	):
		"""Cached parameter values. `target` is a parameter entity id or a `{system}/{path}`; with a
		path target the field joins it with a dot (`.../PID1/PV.CV`), with an id target it goes in
		`p=`. Times are ISO-8601; `aggregation` is one of AGGREGATIONS, `interval` its seconds."""
		query = {"StartTime": start_time, "EndTime": end_time, "Interval": interval}
		if aggregation:
			if aggregation not in AGGREGATIONS:
				raise EdgeError(
					f"Unknown aggregation {aggregation!r}; expected one of {', '.join(AGGREGATIONS)}"
				)
			query["Aggregation"] = aggregation
		if str(target).strip().isdigit():
			if field:
				query["p"] = field
			return self.get(f"history/{urllib.parse.quote(str(target), safe='')}", query)
		path = str(target)
		if field:
			path = f"{path}.{field}"
		return self.get("history", {**query, "path": path})

	def alarms(
		self,
		start_time: str | None = None,
		end_time: str | None = None,
		page_size: int | None = None,
		page: int | None = None,
		filters: dict | None = None,
	):
		"""Cached alarms and events (`ae`), paged with PS/PN. `filters` are property filters such as
		`{"Level": "Critical,Warning"}` or `{"module": "PID-111"}`."""
		query = {
			"StartTime": start_time,
			"EndTime": end_time,
			"PS": _page_size(page_size),
			"PN": page,
			**(filters or {}),
		}
		return self.get("ae", query)

	def batch_events(
		self,
		start_time: str | None = None,
		end_time: str | None = None,
		page_size: int | None = None,
		page: int | None = None,
		filters: dict | None = None,
	):
		"""Cached batch events (`batchevent`), paged the same way as alarms."""
		query = {
			"StartTime": start_time,
			"EndTime": end_time,
			"PS": _page_size(page_size),
			"PN": page,
			**(filters or {}),
		}
		return self.get("batchevent", query)


def _selection(value) -> str | None:
	"""A `p=`/`r=` selection: None omits it, 1/True asks for everything, a list joins with commas."""
	if value is None:
		return None
	if value is True or value == 1 or value == "1":
		return "1"
	if isinstance(value, (list, tuple)):
		return ",".join(str(v) for v in value)
	return str(value)


def _page_size(page_size: int | None) -> int | None:
	if page_size is None:
		return None
	return max(1, min(int(page_size), MAX_PAGE_SIZE))


def token_from(data) -> str | None:
	"""The access token out of the GetAuthToken answer. The published guide shows a generated
	token without fixing the JSON field name, so the usual spellings are tried in order."""
	if isinstance(data, str) and data.strip():
		return data.strip()
	if not isinstance(data, dict):
		return None
	for key in TOKEN_FIELDS:
		value = data.get(key)
		if isinstance(value, str) and value.strip():
			return value.strip()
	return None


def error_from_response(response: Response, prefix: str = "DeltaV Edge rejected the request") -> EdgeError:
	"""Turn an HTTP error into an EdgeError. The message body is included when it is short text."""
	status = response.status
	message = ""
	try:
		data = response.json()
		if isinstance(data, dict):
			for key in ("message", "Message", "error", "error_description", "title"):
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
	return EdgeError(text, status=status, transient=transient)
