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

"""JSON over HTTPS with the standard library: retries on rate limits and server errors, and error
messages that never carry request headers, so an API key cannot end up in a log or a report."""

from __future__ import annotations

import http.cookiejar
import ipaddress
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable

RETRY_STATUSES = {408, 409, 425, 429, 500, 502, 503, 504, 529}
# Statuses that say the request was not processed, so even a non-idempotent call may be sent again.
NOT_PROCESSED = {425, 429, 503, 529}
# Header names that carry a credential; they never follow a redirect to another origin.
CREDENTIAL_HEADERS = {
	"authorization",
	"cookie",
	"x-api-key",
	"api-key",
	"x-goog-api-key",
	"x-frappe-csrf-token",
}
MAX_RETRY_AFTER = 60.0
BODY_LIMIT = 2000


class HttpError(Exception):
	"""A request that failed. `status` is None when no response arrived."""

	def __init__(self, url: str, status: int | None, body: str, retry_after: float | None = None):
		self.url = _strip_query(url)
		self.status = status
		self.body = body[:BODY_LIMIT]
		self.retry_after = retry_after
		super().__init__(f"{self.url}: HTTP {status if status is not None else 'no response'}: {self.body}")


def _strip_query(url: str) -> str:
	"""The URL without its query string, where some APIs put keys."""
	parts = urllib.parse.urlsplit(url)
	return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def check_url(url: str) -> str:
	parts = urllib.parse.urlsplit(url or "")
	if parts.scheme not in ("http", "https") or not parts.hostname:
		raise ValueError(f"expected an http(s) URL with a host, got {_strip_query(url or '')!r}")
	return url


def is_local_host(host: str) -> bool:
	"""Loopback, a private address, or a single-label name such as a compose service (`web`)."""
	host = (host or "").strip("[]").lower()
	if not host:
		return False
	if host == "localhost" or ("." not in host and ":" not in host):
		return True
	try:
		address = ipaddress.ip_address(host)
	except ValueError:
		return host.endswith(".localhost")
	return address.is_loopback or address.is_private


def check_credentialed_url(url: str) -> str:
	"""A URL that credentials may be sent to: https, or plain http only to a local host."""
	check_url(url)
	parts = urllib.parse.urlsplit(url)
	host = parts.hostname or ""
	if parts.scheme != "https" and not is_local_host(host):
		raise ValueError(f"credentials go only over https to {parts.hostname}; got {_strip_query(url)!r}")
	return url


def _origin(url: str) -> tuple[str, str, int | None]:
	parts = urllib.parse.urlsplit(url)
	return parts.scheme, (parts.hostname or "").lower(), parts.port


class SafeRedirects(urllib.request.HTTPRedirectHandler):
	"""Follow a redirect only within https (never down to http), and drop credential headers when the
	redirect leaves the origin."""

	def redirect_request(self, req, fp, code, msg, headers, newurl):
		old, new = _origin(req.full_url), _origin(newurl)
		if old[0] == "https" and new[0] != "https":
			raise urllib.error.HTTPError(newurl, code, "refused a redirect from https to http", headers, fp)
		follow = super().redirect_request(req, fp, code, msg, headers, newurl)
		if follow is not None and old != new:
			follow.headers = _without_credentials(follow.headers)
			follow.unredirected_hdrs = _without_credentials(follow.unredirected_hdrs)
		return follow


def _without_credentials(headers: dict) -> dict:
	return {k: v for k, v in headers.items() if k.lower() not in CREDENTIAL_HEADERS}


def _retry_after(value: str | None) -> float | None:
	if not value:
		return None
	try:
		return min(max(float(value), 0.0), MAX_RETRY_AFTER)
	except ValueError:
		return None


class Client:
	"""One HTTP client. `cookies=True` keeps a session cookie (for a FoaMES desk login)."""

	def __init__(
		self,
		timeout: float = 120.0,
		retries: int = 3,
		cookies: bool = False,
		sleep: Callable[[float], None] = time.sleep,
	):
		self.timeout = timeout
		self.retries = retries
		self.sleep = sleep
		handlers: list = [SafeRedirects()]
		if cookies:
			self.jar = http.cookiejar.CookieJar()
			handlers.append(urllib.request.HTTPCookieProcessor(self.jar))
		self.opener = urllib.request.build_opener(*handlers)

	def request(
		self,
		method: str,
		url: str,
		*,
		headers: dict | None = None,
		json_body=None,
		form: dict | None = None,
		idempotent: bool = True,
	) -> tuple[int, dict, bytes]:
		"""(status, response headers, body). Raises HttpError for a 4xx/5xx after retries.

		A call that is not idempotent (a write) is sent again only when the server said it did not
		process it (429, 503 and the like); a timeout or a 500 may mean it already took effect."""
		check_url(url)
		data = None
		all_headers = {"Accept": "application/json", "User-Agent": "foames-agent-stacks/0.1"}
		if json_body is not None:
			data = json.dumps(json_body).encode()
			all_headers["Content-Type"] = "application/json"
		elif form is not None:
			data = urllib.parse.urlencode(form).encode()
			all_headers["Content-Type"] = "application/x-www-form-urlencoded"
		all_headers.update(headers or {})
		attempt = 0
		while True:
			attempt += 1
			req = urllib.request.Request(url, data=data, headers=all_headers, method=method)
			try:
				with self.opener.open(req, timeout=self.timeout) as response:
					return response.status, dict(response.headers), response.read()
			except urllib.error.HTTPError as e:
				body = e.read().decode("utf-8", "replace")
				error = HttpError(url, e.code, body, _retry_after(e.headers.get("Retry-After")))
				retryable = e.code in (RETRY_STATUSES if idempotent else NOT_PROCESSED)
				if not retryable or attempt > self.retries:
					raise error from None
			except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
				error = HttpError(url, None, str(getattr(e, "reason", e)))
				if not idempotent or attempt > self.retries:
					raise error from None
			self.sleep(error.retry_after if error.retry_after is not None else min(2.0**attempt, 30.0))

	def json(self, method: str, url: str, **kwargs):
		status, _, body = self.request(method, url, **kwargs)
		if status == 202 or not body:
			return None
		try:
			return json.loads(body)
		except json.JSONDecodeError:
			raise HttpError(
				url, status, "response is not JSON: " + body[:200].decode("utf-8", "replace")
			) from None
