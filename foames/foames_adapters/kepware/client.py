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

"""Read-only client for the Kepware (PTC / Velotic) Configuration API, standard library only.

Written from PTC's public Configuration API documentation: the service is a Windows
service on the Kepware server that answers HTTPS REST at
`{base}/config/{version}/project/...` — for example
`/config/v1/project/channels`, then `/channels/{channel}/devices`,
`/devices/{device}/tags` and `/devices/{device}/tag_groups/{group}/tags`. Objects
are flat JSON dictionaries whose property names carry their namespace
(`common.ALLTYPES_NAME`, `servermain.TAG_ADDRESS`, ...). The default HTTPS port is
57512 on Kepware Server (KEPServerEX) and 57513 on Kepware Edge; the base URL on
Kepware Settings carries it.

The Configuration API also accepts POST/PUT/DELETE for project changes; this client
only ever GETs — changing a running Kepware project is a separate, gated decision.

Authentication is the site's choice of two documented modes: HTTP Basic with a
Kepware user that has read rights (a dedicated read-only user is the documented
recommendation over the Administrator account), or a bearer token where the server
is joined to Active Directory.

The HTTP call goes through a transport function, so tests can run without a server.
"""

from __future__ import annotations

import base64
import urllib.parse

from foames.foames_adapters.rest_transport import HttpResponse as Response
from foames.foames_adapters.rest_transport import error_detail, urllib_transport

DEFAULT_VERSION = "v1"
AUTH_BASIC = "basic"
AUTH_BEARER = "bearer"
TRANSIENT_STATUSES = {408, 429, 500, 502, 503, 504}


class KepwareError(Exception):
	"""Kepware answered with an error, or could not be reached.

	`transient` is True when trying again later may succeed (server errors, throttling,
	timeouts, network failures). A rejected credential, a missing object or a bad path
	is not transient: it needs a person to fix the connection.
	"""

	def __init__(self, message, status=None, transient=False):
		super().__init__(message)
		self.status = status
		self.transient = transient


def default_transport(cafile: str | None = None):
	"""The shared urllib transport, with a bad CA bundle reported as a KepwareError."""
	try:
		return urllib_transport(cafile)
	except OSError as e:
		raise KepwareError(f"Could not load the CA bundle: {e}")


class ConfigClient:
	"""GET access to one Kepware server's project configuration."""

	def __init__(
		self,
		base_url: str,
		auth_method: str = AUTH_BASIC,
		username: str = "",
		password: str = "",
		token: str = "",
		api_version: str = DEFAULT_VERSION,
		timeout: float = 30.0,
		cafile: str | None = None,
		transport=None,
	):
		self.base_url = base_url.strip().rstrip("/")
		self.auth_method = (auth_method or AUTH_BASIC).strip() or AUTH_BASIC
		self.username = username
		self.password = password
		self.token = token
		self.api_version = (api_version or DEFAULT_VERSION).strip() or DEFAULT_VERSION
		self.timeout = timeout
		self.transport = transport or default_transport(cafile)

	# Requests

	def url(self, *parts: str) -> str:
		"""The URL of one project object; each part is one path segment and is quoted,
		so a channel or tag name with spaces or slashes cannot escape its level."""
		path = "/".join(urllib.parse.quote(part, safe="") for part in parts if part != "")
		return f"{self.base_url}/config/{self.api_version}/{path}"

	def headers(self) -> dict:
		headers = {"Accept": "application/json"}
		if self.auth_method == AUTH_BEARER:
			headers["Authorization"] = "Bearer " + self.token.strip()
		else:
			credentials = base64.b64encode(f"{self.username}:{self.password}".encode()).decode()
			headers["Authorization"] = "Basic " + credentials
		return headers

	def get(self, *parts: str):
		"""GET one project path and return the decoded JSON. A 404 is an error, not an
		empty answer: Kepware answers a missing object with 404, and an empty collection
		with 200 and an empty body of items."""
		url = self.url("project", *parts)
		try:
			response = self.transport("GET", url, self.headers(), None, self.timeout)
		except OSError as e:
			raise KepwareError(f"Could not reach Kepware: {e}", transient=True)
		if response.status >= 400:
			raise error_from_response(response)
		try:
			return response.json()
		except (ValueError, AttributeError):
			raise KepwareError("Kepware answered with a body that is not JSON", status=response.status)

	# Collections

	def project(self):
		"""The project root: its properties, and the entry point `test_connection` uses."""
		return self.get()

	def channels(self) -> list:
		return _rows(self.get("channels"))

	def channel(self, channel_name: str):
		return self.get("channels", channel_name)

	def devices(self, channel_name: str) -> list:
		return _rows(self.get("channels", channel_name, "devices"))

	def device(self, channel_name: str, device_name: str):
		return self.get("channels", channel_name, "devices", device_name)

	def tags(self, channel_name: str, device_name: str) -> list:
		return _rows(self.get("channels", channel_name, "devices", device_name, "tags"))

	def tag(self, channel_name: str, device_name: str, tag_name: str):
		return self.get("channels", channel_name, "devices", device_name, "tags", tag_name)

	def tag_groups(self, channel_name: str, device_name: str) -> list:
		return _rows(self.get("channels", channel_name, "devices", device_name, "tag_groups"))

	def group_tags(self, channel_name: str, device_name: str, group_name: str) -> list:
		return _rows(
			self.get("channels", channel_name, "devices", device_name, "tag_groups", group_name, "tags")
		)


def _rows(data) -> list:
	"""The row list out of a collection answer. The Configuration API documents flat
	objects for single items; collection answers have varied across releases, so this
	accepts a bare list, an `items`/`values`/`data` envelope, or a dict keyed by name."""
	if data is None:
		return []
	if isinstance(data, list):
		return [row for row in data if isinstance(row, dict)]
	if isinstance(data, dict):
		for key in ("items", "values", "data", "tags", "devices", "channels", "tag_groups"):
			if isinstance(data.get(key), list):
				return [row for row in data[key] if isinstance(row, dict)]
		rows = [
			dict(row, _name=name) if isinstance(row, dict) else {"_name": name} for name, row in data.items()
		]
		return rows
	return []


def name_of(row: dict, *candidates: str) -> str:
	"""The display name of a configuration object: the first candidate property that
	has a value (NAME_KEYS by default), then `_name` (a dict-keyed answer), then an
	empty string."""
	for key in candidates or NAME_KEYS:
		value = row.get(key)
		if value not in (None, ""):
			return str(value)
	return str(row.get("_name") or "")


NAME_KEYS = ("common.ALLTYPES_NAME", "NAME", "name")


def error_from_response(response: Response) -> KepwareError:
	"""Turn an HTTP error into a KepwareError. Error bodies may carry a message under
	`message`/`error`/`title` or be plain text."""
	status = response.status
	message = ""
	try:
		message = error_detail(response.json(), ("message", "error", "title", "detail"))
	except (ValueError, AttributeError):
		pass
	if not message and response.body:
		message = response.body[:300].decode("utf-8", "replace").strip()
	text = f"Kepware rejected the request (HTTP {status})"
	if message:
		text += f": {message}"
	return KepwareError(text, status=status, transient=status in TRANSIENT_STATUSES)
