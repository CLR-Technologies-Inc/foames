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

"""A small read-only HTTP client the REST sources share. Standard library only.

Only GET is offered: the bridge never writes to a historian. Credentials go in headers built from
the environment (see `config.py`) and are never logged or put in a URL.
"""

from __future__ import annotations

import base64
import ipaddress
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request

from foames_historian.model import HistorianError


def basic_auth(username: str, password: str) -> str:
	return "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()


def check_url(url: str) -> str:
	"""The historian URL, if it uses authenticated transport or explicit loopback development."""
	url = (url or "").strip().rstrip("/")
	try:
		parts = urllib.parse.urlsplit(url)
		parts.port  # Reject malformed ports while validating the URL.
	except ValueError:
		parts = None
	if (
		parts
		and parts.hostname
		and parts.username is None
		and parts.password is None
		and not parts.fragment
		and not any(ord(char) <= 32 for char in url)
		and (parts.scheme == "https" or (parts.scheme == "http" and _is_local(parts.hostname)))
	):
		return url
	raise HistorianError(
		f"the historian URL must be an https:// address (http:// only to this computer), not {url!r}"
	)


def _is_local(host: str | None) -> bool:
	if (host or "").lower() == "localhost":
		return True
	try:
		return ipaddress.ip_address(host or "").is_loopback
	except ValueError:
		return False


def _origin(url: str) -> tuple[str, str | None, int | None]:
	parts = urllib.parse.urlsplit(url)
	port = parts.port or {"http": 80, "https": 443}.get(parts.scheme)
	return parts.scheme, parts.hostname, port


class _NoRedirect(urllib.request.HTTPRedirectHandler):
	"""Follow no redirect: credentials and historian queries stay on the configured origin."""

	@staticmethod
	def redirect_request(req, fp, code, msg, headers, newurl):
		raise urllib.error.HTTPError(
			req.full_url, code, f"redirected to {newurl}; give the final address instead", headers, fp
		)


_OPENER = urllib.request.build_opener(_NoRedirect)
# http:// is allowed only to this computer, so that request must not go through a proxy either.
_LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def _default_open(url: str, context=None):
	if urllib.parse.urlsplit(url).scheme == "http":
		return _LOCAL_OPENER.open
	if context is None:
		return _OPENER.open
	return urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), _NoRedirect).open


class HttpClient:
	def __init__(
		self, base_url: str, *, headers=None, timeout: float = 30, verify=True, ca_file=None, opener=None
	):
		self.base_url = check_url(base_url)
		if verify is not True:
			raise HistorianError("historian TLS certificate and hostname verification cannot be disabled")
		self.headers = {"Accept": "application/json", **(headers or {})}
		self.timeout = timeout
		self._context = None
		if ca_file and urllib.parse.urlsplit(self.base_url).scheme == "https":
			self._context = ssl.create_default_context(cafile=ca_file)
		self._open = opener or _default_open(self.base_url, self._context)

	def url(self, path: str, params=None) -> str:
		if not path:
			url = self.base_url
		elif urllib.parse.urlsplit(path).scheme:
			url = check_url(path)
			if _origin(url) != _origin(self.base_url):
				raise HistorianError(f"the historian response changed origin to {_safe(url)}")
		elif path.startswith("//"):
			raise HistorianError("the historian response contained a network-path URL")
		else:
			url = f"{self.base_url}/{path.lstrip('/')}"
		if params:
			query = urllib.parse.urlencode([(k, v) for k, v in params.items() if v is not None], doseq=True)
			url += ("&" if "?" in url else "?") + query
		return url

	def get_json(self, path: str, params=None):
		request = urllib.request.Request(self.url(path, params), method="GET", headers=self.headers)
		try:
			with self._open(request, timeout=self.timeout) as response:
				body = response.read()
		except urllib.error.HTTPError as e:
			raise HistorianError(f"{_safe(request.full_url)} answered {e.code}: {_reason(e)}") from e
		except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
			raise HistorianError(f"cannot reach {_safe(request.full_url)}: {e}") from e
		try:
			return json.loads(body or b"null")
		except ValueError as e:
			raise HistorianError(f"{_safe(request.full_url)} did not answer JSON") from e


def _safe(url: str) -> str:
	"""The URL without its query string, for messages (queries can hold tag names, never secrets,
	but keep messages short)."""
	return url.split("?", 1)[0]


def _reason(error) -> str:
	if 300 <= getattr(error, "code", 0) < 400:
		return str(error.msg)
	try:
		return error.read().decode("utf-8", errors="replace")[:300]
	except Exception:
		return str(error)
