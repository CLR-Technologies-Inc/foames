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

"""The shared adapter transport refuses redirects, so a credential header reaches only the
URL the site configured. Runs against a local plain-HTTP server; no vendor needed."""

import http.server
import threading
import unittest
from typing import ClassVar

from foames.foames_adapters.rest_transport import NoRedirect, urllib_transport


class _Handler(http.server.BaseHTTPRequestHandler):
	seen: ClassVar[list] = []

	def do_GET(self):
		_Handler.seen.append((self.path, self.headers.get("Authorization")))
		if self.path == "/start":
			self.send_response(302)
			self.send_header("Location", "/elsewhere")
			self.end_headers()
			return
		self.send_response(200)
		self.end_headers()
		self.wfile.write(b"{}")

	@staticmethod
	def log_message(*args):
		pass


class TestNoRedirect(unittest.TestCase):
	def setUp(self):
		_Handler.seen = []
		self.server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
		threading.Thread(target=self.server.serve_forever, daemon=True).start()

	def tearDown(self):
		self.server.shutdown()
		self.server.server_close()

	def test_a_redirect_comes_back_as_a_response_and_is_not_followed(self):
		send = urllib_transport()
		url = f"http://127.0.0.1:{self.server.server_port}/start"
		response = send("GET", url, {"Authorization": "Bearer secret"}, None, 5)
		self.assertEqual(response.status, 302)
		self.assertEqual([path for path, _ in _Handler.seen], ["/start"])

	def test_the_handler_builds_no_new_request(self):
		self.assertIsNone(
			NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://other.example/")
		)


if __name__ == "__main__":
	unittest.main()
