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

"""Fiix by Rockwell Automation's client for the CMMS API, using only the standard library.

Written from Fiix's published API documentation (fiixlabs.github.io/api-documentation) and the
Apache-2.0 `fiix-cmms-api` / `fiix-cmms-client-js` sources. The API is not RESTful: every call is
a POST to `https://{tenant}.macmms.com/api/` with a JSON body whose `_maCn` names the request
class (`FindRequest`, `FindByIdRequest`, ...). The URL carries `service=cmms`, `action` (the
request class), `accessKey`, `appKey`, `timestamp` (epoch milliseconds), `signatureMethod` and
`signatureVersion`; the `Authorization` header is the lowercase hex HMAC-SHA256 of the URL minus
its `https://` scheme, keyed with the API secret. Fiix answers API errors with HTTP 200 and an
`error` object in the body, so a response is only successful when `error` is absent.

The HTTP call itself goes through a transport function, so tests can run without a Fiix tenant.
"""

from __future__ import annotations

import hashlib
import hmac
import itertools
import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

SERVICE = "cmms"
SIGNATURE_METHOD = "HmacSHA256"
SIGNATURE_VERSION = "1"
# The request envelope fields Fiix's own clients send. There is no Fiix SDK here, so the version
# is the one this client was written against.
CLIENT_VERSION = {"major": 1, "minor": 0, "patch": 0}
MAX_OBJECTS = 1000


@dataclass
class Response:
	status: int
	headers: dict
	body: bytes = b""

	def json(self):
		return json.loads(self.body.decode("utf-8")) if self.body else None


class FiixError(Exception):
	"""Fiix answered with an error, or could not be reached.

	`transient` is True when trying again later may succeed (server errors, throttling, timeouts,
	network failures). A rejected signature or a missing record is not transient: it needs a
	person to fix the keys or the reference.
	"""

	def __init__(self, message, status=None, transient=False, code=None):
		super().__init__(message)
		self.status = status
		self.transient = transient
		self.code = code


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
	"""Where and how to reach one Fiix tenant."""

	base_url: str  # https://{tenant}.macmms.com
	app_key: str = ""
	access_key: str = ""
	secret_key: str = ""
	timeout: float = 30.0
	cafile: str | None = None


class FiixClient:
	def __init__(self, connection: Connection, transport=None):
		self.connection = connection
		self.transport = transport or urllib_transport(connection.cafile)
		self._request_ids = itertools.count(int(time.time() * 1000))

	def api_url(self, action: str) -> tuple[str, str]:
		"""The signed request URL and its Authorization value. The signature covers the URI minus
		the scheme, so the query must be final before signing."""
		base = self.connection.base_url.strip().rstrip("/")
		query = urllib.parse.urlencode(
			[
				("action", action),
				("service", SERVICE),
				("accessKey", self.connection.access_key),
				("appKey", self.connection.app_key),
				("timestamp", str(int(time.time() * 1000))),
				("signatureVersion", SIGNATURE_VERSION),
				("signatureMethod", SIGNATURE_METHOD),
			]
		)
		uri = f"{base}/api/?{query}"
		message = uri
		for scheme in ("https://", "http://"):
			if message.startswith(scheme):
				message = message[len(scheme) :]
				break
		signature = hmac.new(
			self.connection.secret_key.encode("utf-8"), message.encode("utf-8"), hashlib.sha256
		).hexdigest()
		return uri, signature

	def _body(self, request_class: str, **fields) -> bytes:
		payload = {
			"_maCn": request_class,
			"requestId": self._next_request_id(),
			"requestSentUnixTime": int(time.time() * 1000),
			"clientVersion": dict(CLIENT_VERSION),
			**fields,
		}
		return json.dumps(payload).encode("utf-8")

	def _next_request_id(self) -> int:
		try:
			return next(self._request_ids)
		except StopIteration:
			# itertools.count never exhausts; this is only a guard.
			return int(time.time() * 1000)

	def post(self, request_class: str, **fields):
		"""One signed API call. Returns the decoded JSON body; FiixError on transport failure,
		an HTTP error status, or an `error` object in an otherwise-200 answer."""
		url, signature = self.api_url(request_class)
		headers = {
			"Content-Type": "text/plain",
			"Accept": "application/json",
			"Authorization": signature,
		}
		try:
			response = self.transport(
				"POST", url, headers, self._body(request_class, **fields), self.connection.timeout
			)
		except OSError as e:
			raise FiixError(f"Could not reach Fiix: {e}", transient=True)
		if response.status != 200:
			raise error_from_response(response)
		try:
			data = response.json()
		except ValueError:
			raise FiixError("Fiix answered with a non-JSON body", status=response.status) from None
		if data.get("error"):
			raise error_from_body(data["error"], status=response.status)
		return data

	# Requests

	def find(
		self,
		class_name: str,
		fields: str | None = None,
		filters: list | None = None,
		order_by: str | None = None,
		start_index: int = 0,
		max_objects: int = 100,
	):
		"""A FindRequest: the matching objects of one class, paged by startIndex/maxObjects."""
		body = {
			"className": class_name,
			"startIndex": max(int(start_index or 0), 0),
			"maxObjects": max(1, min(int(max_objects or 100), MAX_OBJECTS)),
		}
		if fields:
			body["fields"] = fields
		if filters:
			body["filters"] = filters
		if order_by:
			body["orderBy"] = order_by
		data = self.post("FindRequest", **body)
		objects = data.get("objects")
		return objects if isinstance(objects, list) else []

	def find_by_id(self, class_name: str, object_id, fields: str | None = None):
		"""A FindByIdRequest: one object by its numeric id, or None when there is none."""
		body = {"className": class_name, "id": int(object_id)}
		if fields:
			body["fields"] = fields
		data = self.post("FindByIdRequest", **body)
		obj = data.get("object")
		return obj if isinstance(obj, dict) else None

	def ping(self):
		"""Prove the keys work: one Asset row is enough and works on every tenant."""
		return self.find("Asset", fields="id", max_objects=1)


def error_from_body(error: dict, status: int = 200) -> FiixError:
	"""A Fiix `error` object becomes a FiixError. Fiix's documented error codes do not mark which
	are retryable, so they are treated as rejections; the message and code are kept for the log."""
	if not isinstance(error, dict):
		return FiixError(f"Fiix reported an error: {error}", status=status)
	message = error.get("message") or error.get("code") or "unknown error"
	leg = error.get("leg")
	text = f"Fiix error ({leg}: {message})" if leg else f"Fiix error ({message})"
	return FiixError(text, status=status, code=error.get("code"))


def error_from_response(response: Response, prefix: str = "Fiix rejected the request") -> FiixError:
	"""Turn a non-200 HTTP answer into a FiixError."""
	status = response.status
	message = ""
	try:
		data = response.json()
		if isinstance(data, dict):
			error = data.get("error")
			if isinstance(error, dict) and error.get("message"):
				message = str(error["message"])
			elif data.get("message"):
				message = str(data["message"])
		elif isinstance(data, str) and data.strip():
			message = data.strip()
	except (ValueError, AttributeError):
		pass
	if not message and response.body:
		message = response.body[:300].decode("utf-8", "replace").strip()
	text = f"{prefix} (HTTP {status})"
	if message:
		text += f": {message}"
	return FiixError(text, status=status, transient=status in TRANSIENT_STATUSES)
