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

"""IBM Maximo Manage's client for the REST/JSON (OSLC) API, using only the standard library.

Written from IBM's public Maximo Manage documentation (ibm.com/docs/en/maximo-manage). Every
read is a GET against `{base}/oslc/os/{object-structure}` — for example `mxapiasset` or
`mxapiwodetail` — with the query parameters `lean=1`, `oslc.select`, `oslc.where`,
`oslc.orderBy`, `oslc.pageSize` and `pageno`. The answer boxes records under `member` and page
navigation under `responseInfo` (`nextPage`, `pagenum`, `totalCount`, `totalPages`); a member
may carry its selected attributes inline or only an `href` to fetch.

Authentication is stateless: an `apikey` header for an API key (the supported mode in Maximo
Manage), or a `maxauth` header with base64 `user:password` for the older native scheme. Other
Maximo deployments authenticate with BASIC or FORM sessions; those need cookie handling this
client deliberately does not do — use an API key or MAXAUTH there.

The HTTP call itself goes through a transport function, so tests can run without a Maximo
server.
"""

from __future__ import annotations

import base64
import urllib.parse
from dataclasses import dataclass

from foames.foames_adapters.rest_transport import HttpResponse, urllib_transport

AUTH_APIKEY = "apikey"
AUTH_MAXAUTH = "maxauth"
DEFAULT_PAGE_SIZE = 100
MAX_PAGE_SIZE = 1000


# The shared stdlib transport: TLS with the host's CA store or a given bundle, and no redirects
# followed, so the apikey/maxauth header reaches only the configured server.
Response = HttpResponse


class MaximoError(Exception):
	"""Maximo answered with an error, or could not be reached.

	`transient` is True when trying again later may succeed (server errors, throttling, timeouts,
	network failures). A rejected credential or a missing record is not transient: it needs a
	person to fix the keys or the reference.
	"""

	def __init__(self, message, status=None, transient=False, code=None):
		super().__init__(message)
		self.status = status
		self.transient = transient
		self.code = code


TRANSIENT_STATUSES = {408, 429, 500, 502, 503, 504}


@dataclass
class Connection:
	"""Where and how to reach one Maximo server."""

	base_url: str  # https://{host}/maximo — the context root, without /oslc
	auth_method: str = AUTH_APIKEY  # "apikey" or "maxauth"
	api_key: str = ""
	username: str = ""
	password: str = ""
	timeout: float = 30.0
	cafile: str | None = None


class MaximoClient:
	def __init__(self, connection: Connection, transport=None):
		self.connection = connection
		if transport is None:
			try:
				transport = urllib_transport(connection.cafile)
			except OSError as e:  # a missing or unreadable CA bundle, or a bad TLS setup
				raise MaximoError(f"Could not set up TLS for Maximo: {e}") from None
		self.transport = transport

	def _headers(self) -> dict:
		headers = {"Accept": "application/json"}
		if self.connection.auth_method == AUTH_MAXAUTH:
			credentials = f"{self.connection.username}:{self.connection.password}"
			headers["maxauth"] = base64.b64encode(credentials.encode("utf-8")).decode("ascii")
		elif self.connection.api_key:
			headers["apikey"] = self.connection.api_key
		return headers

	def url(self, path: str, params: dict | None = None) -> str:
		"""One absolute URL under the Maximo context root."""
		base = self.connection.base_url.strip().rstrip("/")
		query = {"lean": "1"}
		if params:
			query.update({k: v for k, v in params.items() if v is not None})
		return f"{base}/{path.lstrip('/')}?{urllib.parse.urlencode(query)}"

	def get(self, path: str, params: dict | None = None):
		"""One GET. Returns the decoded JSON body; MaximoError on transport failure, an HTTP
		error status, or a body that is not a JSON object."""
		url = self.url(path, params)
		try:
			response = self.transport("GET", url, self._headers(), None, self.connection.timeout)
		except OSError as e:
			raise MaximoError(f"Could not reach Maximo: {e}", transient=True)
		if response.status != 200:
			raise error_from_response(response)
		try:
			data = response.json()
		except ValueError:
			raise MaximoError("Maximo answered with a non-JSON body", status=response.status) from None
		if data is None:
			return {}
		if not isinstance(data, dict):
			raise MaximoError("Maximo answered with an unexpected JSON shape", status=response.status)
		return data

	# Reads

	@staticmethod
	def collection_path(os_name: str) -> str:
		return f"oslc/os/{os_name.strip()}"

	def find(
		self,
		os_name: str,
		select: str | None = None,
		where: str | None = None,
		order_by: str | None = None,
		page_size: int = DEFAULT_PAGE_SIZE,
		page: int = 1,
	):
		"""One page of an object structure's members, plus its responseInfo."""
		params = {
			"oslc.select": select,
			"oslc.where": where,
			"oslc.orderBy": order_by,
			"oslc.pageSize": max(1, min(int(page_size or DEFAULT_PAGE_SIZE), MAX_PAGE_SIZE)),
			"pageno": max(int(page or 1), 1),
		}
		data = self.get(self.collection_path(os_name), params)
		return data.get("member") or [], data.get("responseInfo") or {}

	def find_one(self, os_name: str, where: str, select: str | None = None):
		"""The first member matching `where`, or None. The member's attributes are used when
		they are inline; otherwise its `href` is fetched."""
		members, _ = self.find(os_name, select=select, where=where, page_size=2)
		if not members:
			return None
		member = members[0]
		if not isinstance(member, dict):
			return None
		attributes = {k: v for k, v in member.items() if k != "href"}
		if attributes:
			return attributes
		href = member.get("href")
		if not href:
			return None
		return self.follow_href(href, select)

	def follow_href(self, href: str, select: str | None = None):
		"""Fetch a member href with the same lean JSON the collection reads use.

		Maximo builds member links from its public URI, which can name another host, port or
		scheme than the configured base URL (a proxy, a load balancer). Only the link's path
		and query are kept; they are sent to the configured HTTPS origin, so the credentials
		never leave the server the site set up. A relative link resolves against the same
		origin, or against the context root when it has no leading slash."""
		base = self.connection.base_url.strip().rstrip("/")
		origin = urllib.parse.urlsplit(base)
		link = urllib.parse.urlsplit(href.strip())
		if link.scheme or link.netloc or href.strip().startswith("/"):
			path = link.path
		else:
			path = f"{origin.path.rstrip('/')}/{link.path.lstrip('/')}"
		query = dict(urllib.parse.parse_qsl(link.query))
		query["lean"] = "1"
		if select:
			query["oslc.select"] = select
		url = urllib.parse.urlunsplit((origin.scheme, origin.netloc, path, urllib.parse.urlencode(query), ""))
		try:
			response = self.transport("GET", url, self._headers(), None, self.connection.timeout)
		except OSError as e:
			raise MaximoError(f"Could not reach Maximo: {e}", transient=True)
		if response.status != 200:
			raise error_from_response(response)
		try:
			data = response.json()
		except ValueError:
			raise MaximoError("Maximo answered with a non-JSON body", status=response.status) from None
		return data if isinstance(data, dict) else None

	def ping(self):
		"""Prove the credentials work: one Asset row is enough on every Manage install."""
		return self.find("mxapiasset", select="assetnum", page_size=1)[0]

	def object_structures(self):
		"""The names of the API-enabled object structures, from the OSLC root's member list."""
		data = self.get("oslc/os", {"oslc.pageSize": MAX_PAGE_SIZE})
		names = (m.get("title") or m.get("name") for m in data.get("member") or [] if isinstance(m, dict))
		return [name for name in names if name]


def error_from_response(response: Response, prefix: str = "Maximo rejected the request") -> MaximoError:
	"""Turn a non-200 HTTP answer into a MaximoError. Maximo error bodies vary (OSLC error
	documents, JSON messages); the message is extracted tolerantly."""
	status = response.status
	message = ""
	try:
		data = response.json()
		if isinstance(data, dict):
			for key in ("message", "reason", "error", "oslc:Error"):
				value = data.get(key)
				if isinstance(value, dict) and value.get("message"):
					message = str(value["message"])
					break
				if isinstance(value, str) and value.strip():
					message = value
					break
		elif isinstance(data, str) and data.strip():
			message = data.strip()
	except ValueError:
		pass
	if not message and response.body:
		message = response.body[:300].decode("utf-8", "replace").strip()
	text = f"{prefix} (HTTP {status})"
	if message:
		text += f": {message}"
	return MaximoError(text, status=status, transient=status in TRANSIENT_STATUSES)
