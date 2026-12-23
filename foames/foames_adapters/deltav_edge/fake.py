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

"""A scripted stand-in for a DeltaV Edge node, used by the tests."""

import json
import urllib.parse

from foames.foames_adapters.deltav_edge.rest import Response

TOKEN = {"access_token": "test-token", "expires_in": 86399}


class FakeEdge:
	"""Answers requests from a list of (method, path fragment, response) rules, first match wins.

	A rule's response may be a Response, an exception to raise, or a callable taking the request.
	Rules marked `once` are dropped after their first use. Every request is recorded in
	`requests`. A token request is answered with a bearer token unless a rule for
	"GetAuthToken" says otherwise.
	"""

	def __init__(self):
		self.rules = []
		self.requests = []

	def on(self, method, fragment, response, once=False):
		self.rules.append([method, fragment, response, once])
		return self

	def __call__(self, method, url, headers, body, timeout):
		parsed = urllib.parse.urlsplit(url)
		query = dict(urllib.parse.parse_qsl(parsed.query))
		is_form = (headers.get("Content-Type") or "").startswith("application/x-www-form-urlencoded")
		request = {
			"method": method,
			"url": url,
			"path": urllib.parse.unquote(parsed.path),
			"query": query,
			"headers": headers,
			"body": urllib.parse.parse_qs(body.decode()) if body and is_form else body,
		}
		self.requests.append(request)
		for rule in list(self.rules):
			rule_method, fragment, response, once = rule
			if rule_method == method and fragment in request["path"]:
				if once:
					self.rules.remove(rule)
				if isinstance(response, Exception):
					raise response
				if callable(response):
					return response(request)
				return response
		if "GetAuthToken" in request["path"]:
			return ok(TOKEN)
		return Response(404, {}, b"")


def ok(data, status=200, headers=None):
	return Response(status, headers or {}, json.dumps(data).encode())


def entity(entity_id="123", kind="Control Module", name="PID-101", **extra):
	"""A plausible graph entity record for the tests."""
	return {
		"id": str(entity_id),
		"type": kind,
		"name": name,
		"path": "PH-MS-EDGE-PP_S/" + name,
		**extra,
	}
