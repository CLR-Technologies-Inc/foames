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

"""A scripted stand-in for a Fiix tenant, used by the tests."""

import json
import urllib.parse

from foames.foames_adapters.fiix.client import Response


def find_response(objects, total=None):
	return {
		"_maCn": "FindResponse",
		"objects": objects,
		"totalObjects": len(objects) if total is None else total,
	}


def find_by_id_response(obj):
	return {"_maCn": "FindByIdResponse", "object": obj}


def ok(data, status=200, headers=None):
	return Response(status, headers or {}, json.dumps(data).encode())


def asset(object_id=408677, name="Compressor-101", **extra):
	"""A plausible Fiix Asset record for the tests."""
	return {
		"id": object_id,
		"className": "Asset",
		"strName": name,
		"strCode": f"A-{object_id}",
		"strDescription": "Rotary compressor",
		"intKind": 4,
		"intAssetLocationID": 408608,
		"intSiteID": 12,
		**extra,
	}


class FakeFiix:
	"""Answers requests from a list of (fragment, response) rules, first match wins.

	A rule's fragment is matched against the request's `{_maCn}/{className}` key (so
	"FindByIdRequest", "FindRequest/Asset" or "Asset" all work) or against the URL path. A
	rule's response may be a Response, an exception to raise, or a callable taking the request.
	Rules marked `once` are dropped after their first use. Every request is recorded in
	`requests`, with the parsed body and query. With no matching rule a FindRequest answers an
	empty page and a FindByIdRequest answers no object, the way an empty tenant would.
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
		try:
			payload = json.loads(body.decode("utf-8")) if body else {}
		except ValueError:
			payload = {}
		request = {
			"method": method,
			"url": url,
			"path": urllib.parse.unquote(parsed.path),
			"query": query,
			"headers": headers,
			"body": payload,
			"key": f"{payload.get('_maCn', '')}/{payload.get('className', '')}",
		}
		self.requests.append(request)
		for rule in list(self.rules):
			fragment, response, once = rule
			if fragment in request["key"] or fragment in request["path"]:
				if once:
					self.rules.remove(rule)
				if isinstance(response, Exception):
					raise response
				if callable(response):
					return response(request)
				return response
		request_class = payload.get("_maCn", "")
		if request_class == "FindByIdRequest":
			return ok(find_by_id_response(None))
		return ok(find_response([]))
