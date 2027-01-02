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

"""The stdlib pieces every adapter REST client shares: the response type, the urllib
transport and the error-body reader. Pure — no Frappe imports — so a unit test needs no
site. Each vendor's `rest.py` keeps its own connection, error class and endpoints and
aliases `HttpResponse` as its `Response`.
"""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass
class HttpResponse:
	"""One HTTP answer as an adapter transport returns it."""

	status: int
	headers: dict
	body: bytes = b""

	def json(self):
		return json.loads(self.body.decode("utf-8")) if self.body else None


def ssl_context(cafile: str | None = None):
	"""The TLS context for a transport: the host's CA store, or a given CA bundle file."""
	if cafile:
		return ssl.create_default_context(cafile=cafile)
	return ssl.create_default_context()


class NoRedirect(urllib.request.HTTPRedirectHandler):
	"""Refuse every redirect. urllib's default handler copies the request headers, credentials
	included, onto the redirected request, even to another host or to plain HTTP. With this
	handler a 3xx comes back to the client as an HTTP error response, so a credential only ever
	reaches the URL the site configured."""

	@staticmethod
	def redirect_request(*_args, **_kwargs):
		"""No new request: urllib then raises the 3xx as an HTTPError."""
		return None


def urllib_transport(cafile: str | None = None):
	"""Default transport: urllib over TLS with the host's CA store, or a given CA file.
	Redirects are not followed (see NoRedirect)."""
	opener = urllib.request.build_opener(
		urllib.request.HTTPSHandler(context=ssl_context(cafile)), NoRedirect()
	)

	def send(method: str, url: str, headers: dict, body: bytes | None, timeout: float) -> HttpResponse:
		request = urllib.request.Request(url, data=body, headers=headers, method=method)
		try:
			with opener.open(request, timeout=timeout) as response:
				return HttpResponse(response.status, dict(response.headers.items()), response.read())
		except urllib.error.HTTPError as e:
			return HttpResponse(e.code, dict(e.headers.items()) if e.headers else {}, e.read() or b"")

	return send


def error_detail(data, keys) -> str:
	"""The message an error body carries, under the vendor's own key names: a dict is
	searched for the first present key, a bare string is used as-is."""
	if isinstance(data, dict):
		for key in keys:
			if data.get(key):
				return str(data[key])
	elif isinstance(data, str) and data.strip():
		return data.strip()
	elif data is not None:
		return str(data)
	return ""
