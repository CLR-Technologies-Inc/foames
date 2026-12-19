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

"""A JSON REST client for the MES and MOM systems FoaMES talks to, using only the standard library.

The systems differ in how a caller logs in, so the connection names one of these styles:

- **None**: an open endpoint, or one guarded by the network.
- **Basic**: user name and password (Tulip's API credentials, an on-premise MES user).
- **Bearer Token**: a long-lived token issued by the system, sent as `Authorization: Bearer`.
- **API Key Header**: a key in a header the system names (Plex's `X-Plex-Connect-Api-Key`).
- **OAuth 2.0 Client Credentials**: a client id and secret exchanged at a token URL for a bearer
  token (SAP Digital Manufacturing through XSUAA, Proficy through UAA).

Any extra headers the system needs on every call (a customer or tenant id, an API version) come
with the connection. The HTTP call itself goes through a transport function, so tests can run
without a system.
"""

from __future__ import annotations

import base64
import ipaddress
import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field


@dataclass
class Response:
	status: int
	headers: dict
	body: bytes = b""

	def header(self, name: str) -> str | None:
		name = name.lower()
		for key, value in self.headers.items():
			if key.lower() == name:
				return value
		return None

	def json(self):
		return json.loads(self.body.decode("utf-8")) if self.body else None


class MESError(Exception):
	"""The system answered with an error, or could not be reached.

	`transient` is True when trying again later may succeed (server errors, throttling, timeouts,
	network failures, a rejected login). Validation errors and business rejections are not: they need
	a person to fix the data.

	`maybe_applied` is True when a write may have reached the system before the failure, so a retry
	must first check whether it was applied.
	"""

	def __init__(self, message, status=None, code=None, details=None, transient=False, maybe_applied=False):
		super().__init__(message)
		self.status = status
		self.code = code
		self.details = details or []
		self.transient = transient
		self.maybe_applied = maybe_applied


TRANSIENT_STATUSES = {408, 429, 500, 502, 503, 504}
# A rejected login cannot have applied a write and clears up when the credentials are fixed, so the
# outbox retries it instead of failing the posting and holding its sequence group.
AUTH_STATUSES = {401, 403}

AUTH_NONE = "None"
AUTH_BASIC = "Basic"
AUTH_BEARER = "Bearer Token"
AUTH_API_KEY = "API Key Header"
AUTH_OAUTH = "OAuth 2.0 Client Credentials"
AUTH_METHODS = (AUTH_NONE, AUTH_BASIC, AUTH_BEARER, AUTH_API_KEY, AUTH_OAUTH)


def _is_loopback(host: str | None) -> bool:
	if (host or "").lower() == "localhost":
		return True
	try:
		return ipaddress.ip_address(host or "").is_loopback
	except ValueError:
		return False


def _url_parts(url: str, label: str) -> urllib.parse.SplitResult:
	unsafe_character = "\\" in url or any(ord(char) < 32 or ord(char) == 127 for char in url)
	if not url or url != url.strip() or unsafe_character:
		raise ValueError(f"{label} is not a safe URL: {url!r}")
	try:
		parts = urllib.parse.urlsplit(url)
		# Accessing these properties also rejects malformed ports and bracketed hosts.
		parts.port
		host = parts.hostname
	except ValueError as e:
		raise ValueError(f"{label} is not a valid URL: {url!r}") from e
	if (
		parts.scheme not in ("http", "https")
		or not host
		or parts.username is not None
		or parts.password is not None
	):
		raise ValueError(f"{label} must be an HTTP(S) URL without embedded credentials")
	if parts.fragment:
		raise ValueError(f"{label} must not contain a fragment")
	if parts.scheme == "http" and not _is_loopback(host):
		raise ValueError(f"{label} must use HTTPS (HTTP is allowed only for loopback development)")
	return parts


def secure_base_url(base_url: str) -> str:
	"""A canonical HTTPS base URL, or HTTP only for an explicit loopback host."""
	parts = _url_parts(base_url, "MES base URL")
	if parts.query:
		raise ValueError("MES base URL must not contain a query")
	host = (parts.hostname or "").lower()
	netloc = f"[{host}]" if ":" in host else host
	if parts.port is not None:
		netloc += f":{parts.port}"
	origin = urllib.parse.urlunsplit((parts.scheme, netloc, "/", "", ""))
	canonical = urllib.parse.urljoin(origin, parts.path.lstrip("/"))
	canonical_parts = urllib.parse.urlsplit(canonical)
	return urllib.parse.urlunsplit(
		(canonical_parts.scheme, canonical_parts.netloc, canonical_parts.path.rstrip("/"), "", "")
	)


def validate_relative_path(path: str) -> str:
	"""Return a relative request target, rejecting every absolute or network-path URL reference."""
	path = str(path or "")
	if path != path.strip() or "\\" in path or any(
		ord(char) < 32 or ord(char) == 127 for char in path
	):
		raise ValueError(f"MES request path is not a safe relative path: {path!r}")
	parts = urllib.parse.urlsplit(path)
	if parts.scheme or parts.netloc or path.startswith("//"):
		raise ValueError(f"MES request path must be relative to the connection: {path!r}")
	if parts.fragment:
		raise ValueError("MES request path must not contain a fragment")
	return path


def _origin(parts: urllib.parse.SplitResult) -> tuple[str, str, int | None]:
	port = parts.port
	if port is None:
		port = 443 if parts.scheme == "https" else 80 if parts.scheme == "http" else None
	return parts.scheme.lower(), (parts.hostname or "").lower(), port


class _NoRedirect(urllib.request.HTTPRedirectHandler):
	"""Never forward connection credentials or fixed headers to a redirect target."""

	def redirect_request(self, req, fp, code, msg, headers, newurl):
		raise urllib.error.HTTPError(
			req.full_url, code, f"redirected to {newurl}; configure the final URL instead", headers, fp
		)


def urllib_transport(cafile: str | None = None):
	"""Default transport: verified TLS, no redirects, and no proxy for loopback development."""
	context = ssl.create_default_context(cafile=cafile) if cafile else ssl.create_default_context()
	opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=context))
	local_opener = urllib.request.build_opener(
		urllib.request.ProxyHandler({}), _NoRedirect, urllib.request.HTTPSHandler(context=context)
	)

	def send(method: str, url: str, headers: dict, body: bytes | None, timeout: float) -> Response:
		request = urllib.request.Request(url, data=body, headers=headers, method=method)
		parts = urllib.parse.urlsplit(url)
		selected = local_opener if parts.scheme == "http" and _is_loopback(parts.hostname) else opener
		try:
			with selected.open(request, timeout=timeout) as response:
				return Response(response.status, dict(response.headers.items()), response.read())
		except urllib.error.HTTPError as e:
			return Response(e.code, dict(e.headers.items()) if e.headers else {}, e.read() or b"")

	return send


@dataclass
class Connection:
	"""Where and how to reach one system."""

	base_url: str
	auth: str = AUTH_NONE
	username: str = ""
	password: str = ""
	token: str = ""  # Bearer Token
	api_key: str = ""  # API Key Header
	api_key_header: str = "X-API-Key"
	token_url: str = ""  # OAuth 2.0
	client_id: str = ""
	client_secret: str = ""
	scope: str = ""
	# A site, plant or tenant id the system wants in paths and queries, available as {site}.
	site: str = ""
	headers: dict = field(default_factory=dict)
	timeout: float = 30.0
	cafile: str | None = None

	def fill(self, text: str, quote: bool = False) -> str:
		"""`{site}` in a path, query value or header becomes the connection's site; `quote` URL-encodes
		it, for a path (query values are encoded with the rest of the query)."""
		site = urllib.parse.quote(self.site or "", safe="") if quote else (self.site or "")
		return (text or "").replace("{site}", site)


class RestClient:
	def __init__(self, connection: Connection, transport=None):
		self.connection = connection
		self._base_url = secure_base_url(connection.base_url)
		self._base_origin = _origin(urllib.parse.urlsplit(self._base_url))
		self.transport = transport or urllib_transport(connection.cafile)
		self._token: tuple[str, float] | None = None

	# URLs

	def url(self, path: str, query: dict | None = None) -> str:
		"""Resolve one relative path under the connection's fixed, origin-bound base URL."""
		path = validate_relative_path(self.connection.fill(path, quote=True))
		url = urllib.parse.urljoin(self._base_url.rstrip("/") + "/", path.lstrip("/"))
		if _origin(urllib.parse.urlsplit(url)) != self._base_origin:
			raise ValueError("MES request path resolved outside the connection origin")
		if query:
			pairs = [(k, self.connection.fill(str(v))) for k, v in query.items() if v is not None]
			url += ("&" if "?" in url else "?") + urllib.parse.urlencode(
				pairs, quote_via=urllib.parse.quote, safe="$,'()="
			)
		return url

	# Authentication

	def auth_headers(self) -> dict:
		c = self.connection
		if c.auth == AUTH_BASIC:
			raw = f"{c.username}:{c.password}".encode()
			return {"Authorization": "Basic " + base64.b64encode(raw).decode("ascii")}
		if c.auth == AUTH_BEARER:
			return {"Authorization": "Bearer " + c.token}
		if c.auth == AUTH_API_KEY:
			return {c.api_key_header or "X-API-Key": c.api_key}
		if c.auth == AUTH_OAUTH:
			return {"Authorization": "Bearer " + self.access_token()}
		return {}

	def access_token(self) -> str:
		if self._token and self._token[1] > time.time() + 30:
			return self._token[0]
		c = self.connection
		if not c.token_url:
			raise MESError("OAuth 2.0 client credentials need a token URL")
		token_parts = _url_parts(c.token_url, "OAuth token URL")
		token_url = urllib.parse.urlunsplit(token_parts)
		form = {"grant_type": "client_credentials"}
		if c.scope:
			form["scope"] = c.scope
		basic = base64.b64encode(f"{c.client_id}:{c.client_secret}".encode()).decode("ascii")
		response = self.send(
			"POST",
			token_url,
			{
				"Authorization": "Basic " + basic,
				"Content-Type": "application/x-www-form-urlencoded",
				"Accept": "application/json",
			},
			urllib.parse.urlencode(form).encode(),
			idempotent=True,
		)
		if response.status != 200:
			raise error_from_response(response, "OAuth token request failed", write=False)
		data = response.json() or {}
		if not isinstance(data, dict) or not data.get("access_token"):
			raise MESError("OAuth token response carries no access_token", status=response.status)
		self._token = (data["access_token"], time.time() + float(data.get("expires_in") or 300))
		return self._token[0]

	def headers(self, extra: dict | None = None) -> dict:
		headers = {"Accept": "application/json"}
		headers.update({k: self.connection.fill(v) for k, v in (self.connection.headers or {}).items()})
		headers.update(self.auth_headers())
		headers.update(extra or {})
		return headers

	# Requests

	def send(
		self, method: str, url: str, headers: dict, body: bytes | None = None, *, idempotent: bool = False
	) -> Response:
		"""One HTTP call. Transport failures become transient errors; `idempotent` marks a request
		(a token fetch, a read, an upsert) whose loss cannot have left a half-done change."""
		try:
			return self.transport(method, url, headers, body, self.connection.timeout)
		except (OSError, TimeoutError) as e:
			raise MESError(
				f"Could not reach the system: {e}",
				transient=True,
				maybe_applied=method not in ("GET", "HEAD") and not idempotent,
			)

	def get(self, path: str, query: dict | None = None):
		"""GET a resource. Returns the decoded JSON, or None when the system answers 404."""
		url = self.url(path, query)
		response = self.send("GET", url, self.headers())
		if response.status == 404:
			return None
		if not 200 <= response.status < 300:
			raise error_from_response(response, write=False)
		return response.json()

	def get_list(self, path: str, query: dict | None = None) -> list:
		"""GET a collection, as a list, whatever envelope the system uses."""
		return items_of(self.get(path, query))

	def write(self, method: str, path: str, payload, *, idempotent: bool = False):
		"""PUT, POST or PATCH a JSON body. Returns the decoded answer (None for an empty body)."""
		url = self.url(path)
		body = json.dumps(payload).encode("utf-8") if payload is not None else None
		headers = self.headers({"Content-Type": "application/json"} if body is not None else {})
		response = self.send(method, url, headers, body, idempotent=idempotent)
		if not 200 <= response.status < 300:
			raise error_from_response(response, maybe_applied=not idempotent)
		try:
			return response.json() if response.body else None
		except ValueError:
			return {"_raw": response.body[:500].decode("utf-8", "replace")}


ENVELOPE_KEYS = ("value", "results", "content", "items", "data", "records", "Items", "Data")


def items_of(data) -> list:
	"""The list inside a collection answer: the list itself, OData's `value` or `d.results`,
	`_embedded.<anything>`, `content`, `items`, `results`, `data` or `records`. A single record
	that is not wrapped at all (some APIs answer a filtered GET with the one record) is a list of one."""
	if data is None:
		return []
	if isinstance(data, list):
		return data
	if not isinstance(data, dict):
		return []
	if isinstance(data.get("d"), dict):
		return items_of(data["d"])
	embedded = data.get("_embedded")
	if isinstance(embedded, dict):
		for value in embedded.values():
			if isinstance(value, list):
				return value
		return []
	for name in ENVELOPE_KEYS:
		if isinstance(data.get(name), list):
			return data[name]
	if any(name in data for name in ENVELOPE_KEYS) or "page" in data or "_links" in data:
		return []
	return [data] if data else []


def error_from_response(
	response: Response,
	prefix: str = "The system rejected the request",
	*,
	write: bool = True,
	maybe_applied: bool | None = None,
) -> MESError:
	"""Read whatever error body the system sends: `{"errors": [...]}`, `{"error": {"code",
	"message"}}` (also OData's `message.value`), `{"message"}`, `{"detail"}` or `{"title"}`.

	`write` is False for a read or a token fetch: a server error there cannot have changed anything."""
	code, message, details = None, "", []
	try:
		data = response.json()
		if isinstance(data, dict):
			code, message, details = _read_error(data)
		elif isinstance(data, list) and data and isinstance(data[0], dict):
			code, message, details = _read_error({"errors": data})
		elif isinstance(data, str):
			message = data
	except (ValueError, AttributeError):
		message = response.body[:500].decode("utf-8", "replace")
	status = response.status
	transient = status in TRANSIENT_STATUSES or status in AUTH_STATUSES
	text = f"{prefix} (HTTP {status}{', ' + str(code) if code else ''})"
	if message:
		text += f": {message}"
	if maybe_applied is None:
		# A 5xx on a write may come after the write was applied.
		maybe_applied = write and status >= 500
	else:
		maybe_applied = maybe_applied and write and status >= 500
	return MESError(
		text, status=status, code=code, details=details, transient=transient, maybe_applied=maybe_applied
	)


def _read_error(data: dict) -> tuple:
	errors = data.get("errors")
	if isinstance(errors, list) and errors and isinstance(errors[0], dict):
		first = errors[0]
		details = [e for e in errors if isinstance(e, dict)]
		return (
			first.get("code"),
			_text(first.get("message") or first.get("detail") or first.get("title")),
			details,
		)
	error = data.get("error")
	if isinstance(error, dict):
		return error.get("code"), _text(error.get("message") or error.get("description")), [error]
	if isinstance(error, str):
		return data.get("code"), error, []
	for name in ("message", "Message", "detail", "title", "error_description", "errorMessage"):
		if data.get(name):
			return data.get("code") or data.get("errorCode"), _text(data[name]), [data]
	return data.get("code"), "", [data] if data else []


def _text(value) -> str:
	if isinstance(value, dict):  # OData V2: {"lang": "en", "value": "..."}
		return str(value.get("value") or value.get("text") or "")
	return str(value or "")


def odata_literal(value) -> str:
	if isinstance(value, bool):
		return "true" if value else "false"
	if isinstance(value, int | float):
		return str(value)
	return "'" + str(value).replace("'", "''") + "'"


def json_filter(filters: dict) -> str:
	return json.dumps(filters, separators=(",", ":"))
