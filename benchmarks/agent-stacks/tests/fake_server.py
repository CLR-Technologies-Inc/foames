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

"""A local HTTP server that answers from a script and keeps every request, for adapter tests."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeServer:
	"""`routes` maps (method, path) to a list of responses, served in order; each is a dict (sent as
	JSON with status 200), or a tuple (status, body, headers)."""

	def __init__(self, routes: dict):
		self.routes = {k: list(v) for k, v in routes.items()}
		self.requests: list[dict] = []
		server = self

		class Handler(BaseHTTPRequestHandler):
			def log_message(self, *args):
				pass

			def _serve(self, method):
				length = int(self.headers.get("Content-Length") or 0)
				raw = self.rfile.read(length) if length else b""
				path = self.path.split("?", 1)[0]
				body = None
				if raw:
					try:
						body = json.loads(raw)
					except json.JSONDecodeError:
						body = raw.decode()
				server.requests.append(
					{
						"method": method,
						"path": path,
						"query": self.path,
						"headers": dict(self.headers),
						"body": body,
					}
				)
				queue = server.routes.get((method, path))
				if not queue:
					self.send_response(404)
					self.end_headers()
					self.wfile.write(b'{"error": "no route"}')
					return
				answer = queue.pop(0) if len(queue) > 1 else queue[0]
				status, payload, headers = answer if isinstance(answer, tuple) else (200, answer, {})
				data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
				self.send_response(status)
				for key, value in headers.items():
					self.send_header(key, value)
				self.send_header("Content-Length", str(len(data)))
				self.end_headers()
				self.wfile.write(data)

			def do_GET(self):
				self._serve("GET")

			def do_POST(self):
				self._serve("POST")

		self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
		self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
		self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

	def __enter__(self):
		self.thread.start()
		return self

	def __exit__(self, *exc):
		self.httpd.shutdown()
		self.httpd.server_close()

	def bodies(self, path: str) -> list:
		return [r["body"] for r in self.requests if r["path"] == path]
