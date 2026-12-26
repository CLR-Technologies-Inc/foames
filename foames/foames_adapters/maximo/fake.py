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

"""A scripted stand-in for a Maximo server, used by the tests."""

import json
import urllib.parse

from foames.foames_adapters.maximo.client import Response


def member(record, os_name="mxapiasset"):
	"""A collection member the way Maximo answers: the record's attributes plus an href."""
	return {**record, "href": f"https://maximo.example.com/maximo/oslc/os/{os_name}/_abc123"}


def collection(records, os_name="mxapiasset", total=None, page=1, page_size=100):
	"""A Maximo collection answer: `member` records and `responseInfo` page metadata."""
	total_count = len(records) if total is None else total
	return {
		"member": [member(r, os_name) for r in records],
		"responseInfo": {
			"href": f"https://maximo.example.com/maximo/oslc/os/{os_name}",
			"pagenum": page,
			"totalCount": total_count,
			"totalPages": max(1, -(-total_count // max(int(page_size or 100), 1))),
		},
	}


def ok(data, status=200, headers=None):
	return Response(status, headers or {}, json.dumps(data).encode())


def asset(assetnum="PUMP-101", **extra):
	"""A plausible MXAPIASSET record for the tests."""
	return {
		"assetnum": assetnum,
		"description": "Centrifugal pump",
		"status": "OPERATING",
		"location": "BEDFORD",
		"asset.type": "PUMP",
		**extra,
	}


class FakeMaximo:
	"""Answers requests from a list of (fragment, response) rules, first match wins.

	A rule's fragment is matched against the request path (so "oslc/os/mxapiasset" or
	"mxapiasset" works) or against the full URL. A rule's response may be a Response, an
	exception to raise, or a callable taking the request dict. Rules marked `once` are dropped
	after their first use. Every request is recorded in `requests`, with the parsed query.
	With no matching rule a collection answers an empty page and a member href answers no
	record, the way an empty server would.
	"""

	def __init__(self):
		self.rules = []
		self.requests = []

	def on(self, fragment, response, once=False):
		self.rules.append([fragment, response, once])
		return self

	def __call__(self, method, url, headers, body, timeout):
		parsed = urllib.parse.urlsplit(url)
		query = dict(urllib.parse.parse_qsl(parsed.query))
		path = urllib.parse.unquote(parsed.path)
		request = {
			"method": method,
			"url": url,
			"path": path,
			"query": query,
			"headers": headers,
		}
		self.requests.append(request)
		for rule in list(self.rules):
			fragment, response, once = rule
			if fragment in path or fragment in url:
				if once:
					self.rules.remove(rule)
				if isinstance(response, Exception):
					raise response
				if callable(response):
					return response(request)
				return response
		if "/oslc/os/" in path and path.count("/") > 4:
			# A member href, not a collection.
			return ok({})
		return ok(collection([]))
