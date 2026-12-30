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

"""An in-memory stand-in for a Kepware server's Configuration API, for tests.

`FakeKepware` answers GETs on `{base}/config/{version}/project/...` from a scripted
tree. The tree is plain nested dicts:

    {
        "channels": {
            "Channel1": {
                "devices": {
                    "Device1": {
                        "tags": {"Temp": {...}},
                        "tag_groups": {"Group1": {"tags": {...}}},
                    }
                }
            }
        }
    }

A collection GET returns the child mapping's keys as a bare list of row dicts (each
row carries its object name under `common.ALLTYPES_NAME`); a single-object GET
returns the row itself; anything absent answers 404 like the real service. Write
verbs are refused, matching the client's read-only surface.
"""

from __future__ import annotations

import json
import re
import urllib.parse

from foames.foames_adapters.rest_transport import HttpResponse as Response

COLLECTION_SEGMENTS = {"channels", "devices", "tags", "tag_groups"}


class FakeKepware:
	"""Scripted Kepware: `tree` is the project mapping described above."""

	def __init__(self, tree=None, status=200):
		self.tree = tree or {}
		self.status = status
		self.requests = []  # (method, url, headers, body)

	def __call__(self, method, url, headers, body, timeout):
		self.requests.append((method, url, headers, body))
		if method != "GET":
			return Response(405, {}, json.dumps({"message": "Method Not Allowed"}).encode())
		parsed = urllib.parse.urlparse(url)
		match = re.search(r"/config/[^/]+/(.+?)/?$", parsed.path)
		if not match:
			return Response(404, {}, json.dumps({"message": "Not Found"}).encode())
		return self._answer(urllib.parse.unquote(match.group(1)))

	def _answer(self, tail: str):
		if self.status != 200:
			return Response(self.status, {}, json.dumps({"message": "server error"}).encode())
		parts = [part for part in tail.split("/") if part]
		if not parts or parts[0] != "project":
			return Response(404, {}, json.dumps({"message": "Not Found"}).encode())
		segments = parts[1:]
		if not segments:
			return Response(
				200, {}, json.dumps({"PROJECT_ID": 1, "common.ALLTYPES_NAME": "Project"}).encode()
			)
		node = self.tree
		for index, segment in enumerate(segments):
			if not isinstance(node, dict) or segment not in node:
				return Response(404, {}, json.dumps({"message": "Not Found"}).encode())
			child = node[segment]
			last = index == len(segments) - 1
			if last:
				return self._leaf(child, segment in COLLECTION_SEGMENTS)
			node = child
		return Response(404, {}, json.dumps({"message": "Not Found"}).encode())

	@staticmethod
	def _leaf(node, is_collection_hint: bool):
		if isinstance(node, dict) and is_collection_hint:
			rows = []
			for name, value in node.items():
				if isinstance(value, dict):
					rows.append(
						dict(value, **{"common.ALLTYPES_NAME": value.get("common.ALLTYPES_NAME", name)})
					)
				else:
					rows.append({"common.ALLTYPES_NAME": name})
			return Response(200, {}, json.dumps(rows).encode())
		if isinstance(node, dict) and set(node) <= COLLECTION_SEGMENTS:
			# An object node whose children are collections: the single-object answer.
			return Response(200, {}, json.dumps(node).encode())
		return Response(200, {}, json.dumps(node).encode())
