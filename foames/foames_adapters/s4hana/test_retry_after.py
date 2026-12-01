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

"""Synthetic transport faults: server retry deadlines survive every outbox write path."""

import unittest
from datetime import datetime, timezone

from foames.foames_adapters.s4hana import actions, odata, outbox
from foames.foames_adapters.s4hana.fake import FakeS4HANA, csrf, ok
from foames.foames_adapters.s4hana.odata import Connection, ODataClient, Response


class TestRetryAfter(unittest.TestCase):
	def test_delta_seconds_and_http_dates(self):
		now = datetime(2026, 12, 1, 12, 0, 0, 500000, tzinfo=timezone.utc)
		for value, expected in (
			("900", 900),
			(" 0 ", 0),
			("Tue, 01 Dec 2026 12:15:00 GMT", 900),
			("Tue, 01 Dec 2026 11:59:00 GMT", 0),
		):
			with self.subTest(value=value):
				self.assertEqual(odata.retry_after_seconds(value, now=now), expected)

	def test_bad_headers_fall_back_without_breaking_error_handling(self):
		for value in (None, "", "-1", "+2", "1.5", "nan", "inf", "tomorrow", "9" * 5000):
			with self.subTest(value=str(value)[:20]):
				self.assertIsNone(odata.retry_after_seconds(value))

	def test_server_hint_is_a_minimum_in_addition_to_exponential_backoff(self):
		self.assertEqual(outbox.retry_delay(1, retry_after=900), 900)
		self.assertEqual(outbox.retry_delay(3, retry_after=10), 240)
		self.assertEqual(outbox.retry_delay(20, retry_after=86400), 86400)
		self.assertEqual(outbox.retry_delay(20), outbox.MAX_DELAY_SECONDS)

	def test_throttled_create_carries_hint_and_is_not_uncertain(self):
		fake = (
			FakeS4HANA()
			.on("FETCH", "CONFIRMATION", csrf())
			.on("POST", "ProdnOrdConf2", Response(429, {"rEtRy-AfTeR": "900"}))
		)
		result = self.send(fake)
		self.assertEqual((result.status, result.retry_after), ("Retry", 900))

	def test_csrf_throttling_does_not_send_a_post(self):
		fake = FakeS4HANA().on("FETCH", "CONFIRMATION", Response(503, {"Retry-After": "600"}))
		result = self.send(fake)
		self.assertEqual((result.status, result.retry_after), ("Retry", 600))
		self.assertEqual([r["method"] for r in fake.requests], ["GET"])

	def test_oauth_throttling_preserves_server_hint(self):
		fake = FakeS4HANA().on("POST", "/oauth/token", Response(429, {"Retry-After": "800"}))
		client = ODataClient(
			Connection(
				base_url="https://s4.example.com",
				auth="OAuth 2.0 Client Credentials",
				token_url="https://s4.example.com/oauth/token",
			),
			transport=fake,
		)
		result = self.send(fake, client=client)
		self.assertEqual((result.status, result.retry_after), ("Retry", 800))
		self.assertEqual(len(fake.requests), 1)

	def test_uncertain_post_and_failed_verification_never_resend(self):
		fake = (
			FakeS4HANA()
			.on("FETCH", "CONFIRMATION", csrf())
			.on("POST", "ProdnOrdConf2", Response(504, {"Retry-After": "3600"}))
			.on("GET", "ProdnOrdConf2", Response(503, {"Retry-After": "300"}), once=True)
			.on(
				"GET",
				"ProdnOrdConf2",
				ok({"results": [{"ConfirmationGroup": "77", "ConfirmationCount": "1"}]}),
			)
		)
		client = ODataClient(Connection(base_url="https://s4.example.com"), transport=fake)
		first = self.send(fake, client=client)
		second = self.send(fake, client=client, verify=True)
		third = self.send(fake, client=client, verify=True)
		self.assertEqual((first.status, first.retry_after), ("Unknown", 3600))
		self.assertEqual((second.status, second.retry_after), ("Unknown", 300))
		self.assertEqual((third.status, third.document), ("Posted", "77|1"))
		self.assertEqual(sum(r["method"] == "POST" for r in fake.requests), 1)

	def test_action_post_and_verification_carry_hints(self):
		action = actions.ACTIONS["Confirmation Cancellation"]
		parameters = {"ConfirmationGroup": "77", "ConfirmationCount": "1"}
		for verify, status, expected in (
			(False, 429, "Retry"),
			(False, 504, "Unknown"),
			(True, 503, "Unknown"),
		):
			with self.subTest(verify=verify, status=status):
				fake = FakeS4HANA().on("FETCH", "CONFIRMATION", csrf())
				fake.on(
					"GET" if verify else "POST",
					"ProdnOrdConf2" if verify else "CancelProdnOrdConf",
					Response(status, {"Retry-After": "1200"}),
				)
				client = ODataClient(Connection(base_url="https://s4.example.com"), transport=fake)
				result = outbox.send(client, action, parameters, verify_first=verify)
				self.assertEqual((result.status, result.retry_after), (expected, 1200))
				if verify:
					self.assertFalse(any(r["method"] == "POST" for r in fake.requests))

	@staticmethod
	def send(fake, client=None, verify=False):
		operation = outbox.OPERATIONS["Production Order Confirmation"]
		payload = outbox.prepare(operation, {"OrderID": "1000123"}, "retry-evidence")
		client = client or ODataClient(Connection(base_url="https://s4.example.com"), transport=fake)
		return outbox.send(client, operation, payload, verify_first=verify)
