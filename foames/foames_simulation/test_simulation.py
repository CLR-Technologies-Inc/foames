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

"""Tests for the Frappe-side simulation client and lifecycle mirror. No site needed."""

import json
import ssl
import unittest

from foames.foames_simulation.client import (
	_LOOPBACK_OPENER,
	_TLS_CONTEXT,
	ProviderClient,
	ProviderError,
	_default_open,
	_NoRedirect,
)
from foames.foames_simulation.simulation import (
	TransitionError,
	epoch_to_datetime,
	evidence_status,
	is_terminal,
	transition,
)


def fake_transport(routes):
	"""routes: {(method, path): (status, payload)} — path matched without query."""

	def transport(method, url, headers, body, timeout):
		from urllib.parse import urlsplit

		key = (method, urlsplit(url).path)
		entry = routes.get(key)
		if entry is None:
			return 404, {}, {"error": "not found"}
		status, payload = entry
		return status, {"Content-Type": "application/json"}, json.dumps(payload).encode()

	return transport


class ClientTests(unittest.TestCase):
	@staticmethod
	def client(routes, **kw):
		values = {"base_url": "https://worker:8765", "token": "t0k", "timeout": 5}
		values.update(kw)
		return ProviderClient(transport=fake_transport(routes), **values)

	def test_health_and_cases(self):
		client = self.client(
			{
				("GET", "/health"): (200, {"ok": True}),
				("GET", "/cases"): (200, {"ok": True, "cases": [{"name": "pitzdaily"}]}),
			}
		)
		self.assertTrue(client.health()["ok"])
		self.assertEqual(client.cases()[0]["name"], "pitzdaily")

	def test_submit_sends_manifest_and_requester(self):
		seen = {}

		def transport(method, url, headers, body, timeout):
			seen["body"] = json.loads(body.decode())
			seen["auth"] = headers.get("Authorization")
			return (
				202,
				{"Content-Type": "application/json"},
				json.dumps({"ok": True, "run": {"run_id": "r1", "status": "queued"}}).encode(),
			)

		client = ProviderClient("https://w:1", token="sekrit", transport=transport)
		response = client.submit({"case": "pitzdaily", "params": {}}, requester="eng@x")
		self.assertEqual(response["run"]["run_id"], "r1")
		self.assertEqual(seen["body"]["requester"], "eng@x")
		self.assertEqual(seen["auth"], "Bearer sekrit")

	def test_non_loopback_http_is_rejected(self):
		for url in ("http://worker:8765", "http://192.0.2.10:8765"):
			with self.subTest(url=url), self.assertRaisesRegex(ProviderError, "must use HTTPS"):
				ProviderClient(url, token="sekrit", transport=lambda *args: self.fail("transport called"))

	def test_loopback_http_remains_available(self):
		seen = {}

		def transport(method, url, headers, body, timeout):
			seen["url"] = url
			seen["auth"] = headers.get("Authorization")
			return 200, {"Content-Type": "application/json"}, b'{"ok": true}'

		client = ProviderClient("http://127.0.0.1:8765/", token="sekrit", transport=transport)
		self.assertTrue(client.health()["ok"])
		self.assertEqual(seen["url"], "http://127.0.0.1:8765/health")
		self.assertEqual(seen["auth"], "Bearer sekrit")

	def test_redirects_are_not_followed(self):
		from urllib.error import HTTPError
		from urllib.request import Request

		request = Request("https://worker:8765/runs")
		with self.assertRaisesRegex(HTTPError, "configure its final URL"):
			_NoRedirect().redirect_request(request, None, 302, "", {}, "https://other.example/runs")
		calls = []

		def transport(method, url, headers, body, timeout):
			calls.append((url, headers.get("Authorization")))
			return 302, {"Location": "https://other.example/runs"}, None

		client = ProviderClient("https://worker:8765", token="sekrit", transport=transport)
		with self.assertRaisesRegex(ProviderError, "redirect refused"):
			client.submit({"case": "pitzdaily", "params": {}})
		self.assertEqual(calls, [("https://worker:8765/runs", "Bearer sekrit")])

	def test_loopback_http_bypasses_environment_proxies(self):
		self.assertEqual(_default_open("http://127.0.0.1:8765"), _LOOPBACK_OPENER.open)

	def test_https_verifies_certificates_and_hostnames(self):
		self.assertEqual(_TLS_CONTEXT.verify_mode, ssl.CERT_REQUIRED)
		self.assertTrue(_TLS_CONTEXT.check_hostname)

	def test_auth_failure_is_not_retryable(self):
		client = self.client({("GET", "/cases"): (401, {"error": "unauthorized"})})
		with self.assertRaises(ProviderError) as ctx:
			client.cases()
		self.assertFalse(ctx.exception.retryable)

	def test_server_error_retryable(self):
		client = self.client({("GET", "/cases"): (503, {"error": "boom"})})
		with self.assertRaises(ProviderError) as ctx:
			client.cases()
		self.assertTrue(ctx.exception.retryable)

	def test_bad_manifest_is_client_error(self):
		client = self.client({("POST", "/runs"): (400, {"error": "unknown case"})})
		with self.assertRaises(ProviderError) as ctx:
			client.submit({"case": "nope"})
		self.assertEqual(ctx.exception.status, 400)


class LifecycleTests(unittest.TestCase):
	def test_transitions(self):
		self.assertEqual(transition("queued", "running"), "running")
		self.assertEqual(transition("running", "succeeded"), "succeeded")
		with self.assertRaises(TransitionError):
			transition("succeeded", "running")

	def test_terminal_and_evidence(self):
		self.assertTrue(is_terminal("timed_out"))
		self.assertEqual(evidence_status("succeeded"), "Candidate")
		self.assertEqual(evidence_status("failed"), "Not evidence")

	def test_epoch_conversion(self):
		self.assertIsNone(epoch_to_datetime(None))
		self.assertIsNotNone(epoch_to_datetime(1730000000))
		self.assertIsNone(epoch_to_datetime("not a time"))


if __name__ == "__main__":
	unittest.main()
