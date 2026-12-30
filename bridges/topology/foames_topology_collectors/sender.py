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

"""Post a collector report to foames.foames_topology.api.ingest. Standard library only.

Authenticates with a Frappe API key and secret of a user with the FoaMES Integration role
(`Authorization: token <key>:<secret>`). Network errors and 5xx answers are retried with
exponential backoff; a 4xx answer raises at once."""

from __future__ import annotations

import ipaddress
import json
import ssl
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

INGEST_PATH = "/api/method/foames.foames_topology.api.ingest"


class SendError(RuntimeError):
	pass


def check_site(site: str, *, allow_loopback_http: bool = False) -> str:
	"""Require TLS, except for explicitly enabled development traffic to this computer."""
	site = (site or "").strip().rstrip("/")
	parts = urlsplit(site)
	if parts.scheme == "https" and parts.hostname:
		return site
	if parts.scheme == "http" and _is_loopback(parts.hostname):
		if allow_loopback_http:
			return site
		raise SendError(
			"plain HTTP is disabled; pass --allow-loopback-http only for development on this computer"
		)
	raise SendError(
		f"the FoaMES site must be an https:// address, not {site!r}; "
		"plain HTTP can only be explicitly enabled for a loopback address"
	)


def _is_loopback(host: str | None) -> bool:
	if host == "localhost":
		return True
	try:
		return ipaddress.ip_address(host or "").is_loopback
	except ValueError:
		return False


def ingest_url(site: str, *, allow_loopback_http: bool = False) -> str:
	site = check_site(site, allow_loopback_http=allow_loopback_http)
	return site if site.endswith(INGEST_PATH) else site + INGEST_PATH


class _NoRedirect(urllib.request.HTTPRedirectHandler):
	"""Keep an authenticated POST on the exact origin selected by the operator."""

	@staticmethod
	def redirect_request(req, fp, code, msg, headers, newurl):
		raise urllib.error.HTTPError(
			req.full_url, code, f"redirected to {newurl}; give the final address instead", headers, fp
		)


_TLS_CONTEXT = ssl.create_default_context()
_TLS_CONTEXT.check_hostname = True
_TLS_CONTEXT.verify_mode = ssl.CERT_REQUIRED
_OPENER = urllib.request.build_opener(
	urllib.request.HTTPSHandler(context=_TLS_CONTEXT),
	_NoRedirect,
)
# Development HTTP is restricted to this computer and must not escape through an environment proxy.
_LOOPBACK_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def _default_open(url: str):
	return (_LOOPBACK_OPENER if urlsplit(url).scheme == "http" else _OPENER).open


def send(
	report: dict,
	site: str,
	api_key: str,
	api_secret: str,
	*,
	timeout=30,
	retries=4,
	backoff=1.0,
	allow_loopback_http=False,
	opener=None,
	sleep=time.sleep,
) -> dict:
	url = ingest_url(site, allow_loopback_http=allow_loopback_http)
	opener = opener or _default_open(url)
	body = json.dumps({"report": report}, default=str).encode()
	request = urllib.request.Request(
		url,
		data=body,
		method="POST",
		headers={
			"Content-Type": "application/json",
			"Accept": "application/json",
			"Authorization": f"token {api_key}:{api_secret}",
		},
	)
	attempt = 0
	while True:
		try:
			with opener(request, timeout=timeout) as response:
				return json.loads(response.read() or b"{}").get("message") or {}
		except urllib.error.HTTPError as e:
			if e.code < 500 or attempt >= retries:
				detail = _reason(e)
				raise SendError(f"FoaMES answered {e.code}: {detail}") from e
		except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
			if attempt >= retries:
				raise SendError(f"could not reach FoaMES: {e}") from e
		sleep(backoff * (2**attempt))
		attempt += 1


def _reason(error) -> str:
	if 300 <= getattr(error, "code", 0) < 400:
		return str(error.msg)
	try:
		return error.read().decode(errors="replace")[:500]
	except Exception:
		return str(error)
