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

"""The machine-event webhook end to end on a Frappe site: signatures, roles, body shapes, time zones
and what processing does for a Guest caller."""

import json
import time

import frappe
from frappe.permissions import add_user_permission
from frappe.utils import add_to_date, get_datetime, now_datetime

from foames.foames_mes.api import ingest_machine_events, record_event, record_events
from foames.foames_mes.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, sign
from foames.foames_mes.telemetry import MACHINE_EVENTS
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import as_user, fake_request, make_machine, make_user

SECRET = "t0p-s3cret"


def signed_headers(body: bytes, timestamp=None, secret=SECRET):
	timestamp = int(time.time()) if timestamp is None else timestamp
	return {TIMESTAMP_HEADER: str(timestamp), SIGNATURE_HEADER: sign(secret, timestamp, body)}


def make_collector(collector_id, secret, targets, audience=MACHINE_EVENTS, **values):
	doc = (
		frappe.get_doc("Telemetry Collector Settings", collector_id)
		if frappe.db.exists("Telemetry Collector Settings", collector_id)
		else frappe.new_doc("Telemetry Collector Settings")
	)
	doc.update(
		{
			"collector_id": collector_id,
			"audience": audience,
			"allowed_targets": "\n".join(targets),
			"webhook_secret": secret,
			"disabled": 0,
			**values,
		}
	)
	return doc.save(ignore_permissions=True) if doc.name else doc.insert(ignore_permissions=True)


class TestWebhook(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		make_machine("T-WH", source_id="wh-press")
		settings = frappe.get_single("Machine Data Settings")
		settings.signature_tolerance_seconds = 300
		settings.save()
		make_collector("test-machine-collector", SECRET, ["wh-press"])

	@staticmethod
	def post(body, headers=None, user="Guest"):
		if not isinstance(body, bytes):
			body = json.dumps(body).encode()
		with as_user(user), fake_request(body, headers):
			return ingest_machine_events()

	@staticmethod
	def events_of(machine="T-WH"):
		return frappe.get_all(
			"Machine Event",
			{"machine": machine},
			["event_type", "source", "text", "timestamp"],
			order_by="creation asc",
		)

	def test_unsigned_guest_is_rejected(self):
		with self.assertRaises(frappe.AuthenticationError):
			self.post({"machine": "wh-press", "type": "Message", "text": "hi"})
		self.assertEqual(self.events_of(), [])

	def test_signed_guest_is_accepted_as_webhook(self):
		body = json.dumps({"events": [{"machine": "wh-press", "type": "Message", "text": "hi"}]}).encode()
		result = self.post(body, signed_headers(body))
		self.assertEqual(len(result["accepted"]), 1)
		self.assertEqual(result["rejected"], [])
		[event] = self.events_of()
		self.assertEqual((event.event_type, event.source, event.text), ("Message", "Webhook", "hi"))

	def test_signed_idless_request_is_accepted_only_once(self):
		body = json.dumps({"events": [{"machine": "wh-press", "type": "Message", "text": "once"}]}).encode()
		headers = signed_headers(body)
		self.assertEqual(len(self.post(body, headers)["accepted"]), 1)
		replay_headers = dict(headers)
		replay_headers[SIGNATURE_HEADER] = "  " + headers[SIGNATURE_HEADER].upper() + "\n"
		with self.assertRaises(frappe.AuthenticationError):
			self.post(body, replay_headers)
		self.assertEqual(frappe.db.count("Machine Event", {"machine": "T-WH"}), 1)

	def test_distinct_signed_idless_requests_remain_accepted(self):
		body = json.dumps({"events": [{"machine": "wh-press", "type": "Message", "text": "repeat"}]}).encode()
		timestamp = int(time.time())
		self.assertEqual(len(self.post(body, signed_headers(body, timestamp))["accepted"]), 1)
		self.assertEqual(len(self.post(body, signed_headers(body, timestamp + 1))["accepted"]), 1)
		self.assertEqual(frappe.db.count("Machine Event", {"machine": "T-WH"}), 2)

	def test_wrong_secret_tampered_body_and_old_timestamp_are_rejected(self):
		body = json.dumps({"machine": "wh-press", "type": "Message"}).encode()
		with self.assertRaises(frappe.AuthenticationError):
			self.post(body, signed_headers(body, secret="other"))
		with self.assertRaises(frappe.AuthenticationError):
			self.post(body + b" ", signed_headers(body))
		with self.assertRaises(frappe.AuthenticationError):
			self.post(body, signed_headers(body, timestamp=int(time.time()) - 3600))
		with self.assertRaises(frappe.AuthenticationError):
			self.post(body, {SIGNATURE_HEADER: "abc"})

	def test_tolerance_comes_from_settings(self):
		frappe.db.set_single_value("Machine Data Settings", "signature_tolerance_seconds", 7200)
		body = json.dumps({"machine": "wh-press", "type": "Message"}).encode()
		result = self.post(body, signed_headers(body, timestamp=int(time.time()) - 3600))
		self.assertEqual(len(result["accepted"]), 1)

	def test_disabled_collector_cannot_authenticate(self):
		collector = frappe.get_doc("Telemetry Collector Settings", "test-machine-collector")
		collector.disabled = 1
		collector.save(ignore_permissions=True)
		body = json.dumps({"machine": "wh-press", "type": "Message"}).encode()
		with self.assertRaises(frappe.AuthenticationError):
			self.post(body, signed_headers(body))

	def test_collectors_are_target_scoped_and_mixed_batches_fail_closed(self):
		make_machine("T-WH-OTHER", source_id="wh-other")
		make_collector("test-other-collector", "other-secret", ["wh-other"])
		other = {"machine": "wh-other", "type": "Message", "text": "other"}
		body = json.dumps(other).encode()
		with self.assertRaises(frappe.AuthenticationError):
			self.post(body, signed_headers(body))
		self.assertEqual(self.events_of("T-WH-OTHER"), [])

		result = self.post(body, signed_headers(body, secret="other-secret"))
		self.assertEqual(len(result["accepted"]), 1)
		mixed = json.dumps(
			{"events": [other, {"source_id": "wh-press", "type": "Message", "text": "press"}]}
		).encode()
		with self.assertRaises(frappe.AuthenticationError):
			self.post(mixed, signed_headers(mixed, secret="other-secret"))
		self.assertEqual(self.events_of(), [])

	def test_duplicate_secret_is_ambiguous_and_rejected(self):
		make_collector("test-duplicate-secret", SECRET, ["wh-press"])
		body = json.dumps({"machine": "wh-press", "type": "Message"}).encode()
		with self.assertRaises(frappe.AuthenticationError):
			self.post(body, signed_headers(body))
		self.assertEqual(self.events_of(), [])

	def test_previous_secret_supports_bounded_rotation(self):
		collector = frappe.get_doc("Telemetry Collector Settings", "test-machine-collector")
		collector.previous_webhook_secret = SECRET
		collector.previous_secret_valid_until = add_to_date(now_datetime(), hours=1)
		collector.webhook_secret = "new-secret"
		collector.save(ignore_permissions=True)
		body = json.dumps({"machine": "wh-press", "type": "Message", "text": "old key"}).encode()
		self.assertEqual(len(self.post(body, signed_headers(body))["accepted"]), 1)

		collector.previous_secret_valid_until = add_to_date(now_datetime(), seconds=-1)
		collector.save(ignore_permissions=True)
		body = json.dumps({"machine": "wh-press", "type": "Message", "text": "expired key"}).encode()
		with self.assertRaises(frappe.AuthenticationError):
			self.post(body, signed_headers(body))
		self.assertEqual(len(self.post(body, signed_headers(body, secret="new-secret"))["accepted"]), 1)

	def test_body_shapes(self):
		single = json.dumps({"machine": "wh-press", "type": "Message", "text": "one"}).encode()
		self.assertEqual(len(self.post(single, signed_headers(single))["accepted"]), 1)
		many = json.dumps(
			[{"machine": "wh-press", "type": "Message", "text": str(n)} for n in range(3)]
		).encode()
		self.assertEqual(len(self.post(many, signed_headers(many))["accepted"]), 3)
		wrapped = json.dumps({"events": {"machine": "wh-press"}}).encode()
		with self.assertRaises(frappe.ValidationError):
			self.post(wrapped, signed_headers(wrapped))
		bad = b"{not json"
		with self.assertRaises(frappe.ValidationError):
			self.post(bad, signed_headers(bad))

	def test_operator_may_post_unsigned(self):
		make_user("foames-wh-operator@example.com", "FoaMES Operator")
		make_user("foames-wh-quality@example.com", "FoaMES Quality")
		body = {"machine": "wh-press", "type": "Count", "value": 5}
		result = self.post(body, user="foames-wh-operator@example.com")
		self.assertEqual(len(result["accepted"]), 1)
		self.assertEqual(self.events_of()[0].source, "Manual")
		with self.assertRaises(frappe.AuthenticationError):
			self.post(body, user="foames-wh-quality@example.com")
		signed = json.dumps(body).encode()
		with self.assertRaises(frappe.AuthenticationError):
			self.post(signed, signed_headers(signed), user="foames-wh-quality@example.com")

	def test_logged_in_batch_stays_within_machine_user_permissions(self):
		user = "foames-wh-scoped-operator@example.com"
		other = make_machine("T-WH-OTHER", source_id="wh-other")
		make_user(user, "FoaMES Operator")
		frappe.db.delete("User Permission", {"user": user})
		add_user_permission("Machine", "T-WH", user)

		mixed = {
			"events": [
				{"machine": "wh-press", "type": "State", "state": "Down"},
				{"source_id": "wh-other", "event_type": "Message", "text": "not mine"},
			]
		}
		with self.assertRaises(frappe.PermissionError):
			self.post(mixed, user=user)
		self.assertEqual(self.events_of(), [])
		self.assertEqual(self.events_of(other.name), [])
		self.assertEqual(frappe.db.count("Downtime Record", {"machine": "T-WH"}), 0)

		result = self.post(mixed["events"][0], user=user)
		self.assertEqual(len(result["accepted"]), 1)
		self.assertEqual(frappe.db.get_value("Machine", "T-WH", "status"), "Down")
		make_collector("test-other-collector", "other-secret", ["wh-other"])
		bridge_body = json.dumps(mixed["events"][1]).encode()
		result = self.post(bridge_body, signed_headers(bridge_body, secret="other-secret"))
		self.assertEqual(len(result["accepted"]), 1)
		self.assertEqual(self.events_of(other.name)[0].source, "Webhook")

	def test_signed_caller_may_claim_a_gateway_source(self):
		events = [
			{"machine": "wh-press", "type": "Message", "text": "a", "source": "MQTT"},
			{"machine": "wh-press", "type": "Message", "text": "b", "source": "OPC UA"},
			{"machine": "wh-press", "type": "Message", "text": "c", "source": "WAFT"},
			{"machine": "wh-press", "type": "Message", "text": "d", "source": "Root"},
			{"machine": "wh-press", "type": "Message", "text": "e"},
		]
		body = json.dumps({"events": events}).encode()
		result = self.post(body, signed_headers(body))
		self.assertEqual(len(result["accepted"]), 5)
		self.assertEqual(
			[e.source for e in self.events_of()], ["MQTT", "OPC UA", "WAFT", "Webhook", "Webhook"]
		)

	def test_logged_in_caller_cannot_claim_a_source(self):
		make_user("foames-wh-operator2@example.com", "FoaMES Operator")
		body = {"machine": "wh-press", "type": "Message", "text": "hi", "source": "MQTT"}
		result = self.post(body, user="foames-wh-operator2@example.com")
		self.assertEqual(len(result["accepted"]), 1)
		self.assertEqual(self.events_of()[-1].source, "Manual")

	def test_guest_webhook_closes_downtime(self):
		# Processing runs with the webhook's authority: a machine coming back up must close its downtime.
		events = [
			{"machine": "wh-press", "type": "State", "state": "Down", "timestamp": "2026-10-20 08:00:00"},
			{"machine": "wh-press", "type": "State", "state": "Running", "timestamp": "2026-10-20 08:30:00"},
		]
		body = json.dumps({"events": events}).encode()
		result = self.post(body, signed_headers(body))
		self.assertEqual(len(result["accepted"]), 2)
		self.assertEqual(frappe.db.get_value("Machine", "T-WH", "status"), "Running")
		records = frappe.get_all("Downtime Record", {"machine": "T-WH"}, ["status", "duration_minutes"])
		self.assertEqual([(r.status, r.duration_minutes) for r in records], [("Closed", 30)])
		self.assertTrue(
			all(e.processed for e in frappe.get_all("Machine Event", {"machine": "T-WH"}, ["processed"]))
		)


class TestRecordEvents(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		make_machine("T-REC", source_id="rec-1")

	def test_batch_reports_each_rejection_with_its_event(self):
		result = record_events(
			[
				{"machine": "rec-1", "type": "Message", "text": "ok"},
				{"machine": "rec-1", "type": "Count", "value": "many"},
				{"machine": "nobody", "type": "Message"},
				"not an object",
				{"machine": "rec-1", "type": "State", "state": "purple"},
			]
		)
		self.assertEqual(len(result["accepted"]), 1)
		reasons = [r["reason"] for r in result["rejected"]]
		self.assertEqual(len(reasons), 4)
		self.assertTrue(any("counter value" in r for r in reasons))
		self.assertTrue(any("no enabled machine" in r for r in reasons))
		self.assertTrue(any("must be an object" in r for r in reasons))
		self.assertTrue(any("unknown machine state" in r for r in reasons))
		# Rejections keep the order of the batch.
		self.assertEqual(result["rejected"][2]["event"], "not an object")
		self.assertEqual(result["rejected"][3]["event"]["state"], "purple")

	def test_empty_and_none_batches(self):
		self.assertEqual(record_events([]), {"accepted": [], "rejected": []})
		self.assertEqual(record_events(None), {"accepted": [], "rejected": []})

	def test_event_fields_are_stored(self):
		name = record_event(
			{
				"machine": "rec-1",
				"type": "Measurement",
				"name": "temp",
				"value": "71.5",
				"id": "m-1",
				"timestamp": "2026-10-20T08:00:00",
				"extra": {"unit": "C"},
			},
			source="OPC UA",
		)
		event = frappe.get_doc("Machine Event", name)
		self.assertEqual(
			(event.event_type, event.measurement_name, event.value), ("Measurement", "temp", 71.5)
		)
		self.assertEqual((event.source, event.event_key), ("OPC UA", "m-1"))
		self.assertEqual(get_datetime(event.timestamp), get_datetime("2026-10-20 08:00:00"))
		self.assertEqual(json.loads(event.payload)["extra"], {"unit": "C"})
		self.assertEqual(event.processed, 1)
		self.assertEqual(
			get_datetime(frappe.db.get_value("Machine", "T-REC", "last_seen")),
			get_datetime("2026-10-20 08:00:00"),
		)

	def test_duplicate_ids_are_rejected_only_when_given(self):
		record_events(
			[
				{"machine": "rec-1", "type": "Message", "id": "x"},
				{"machine": "rec-1", "type": "Message", "id": "x"},
			]
		)
		self.assertEqual(frappe.db.count("Machine Event", {"machine": "T-REC"}), 1)
		result = record_events(
			[{"machine": "rec-1", "type": "Message"}, {"machine": "rec-1", "type": "Message"}]
		)
		self.assertEqual(len(result["accepted"]), 2)

	def test_unix_and_zoned_timestamps_land_in_site_time(self):
		# Frappe compares stored datetimes with now_datetime() in the site's zone, so a Unix
		# timestamp of "now" must come back as "now" whatever the site's zone is.
		before = now_datetime()
		record_event({"machine": "rec-1", "type": "Message", "timestamp": time.time()})
		record_event(
			{"machine": "rec-1", "type": "Message", "timestamp": frappe.utils.now_datetime().isoformat()}
		)
		record_event({"machine": "rec-1", "type": "Message"})
		stamps = [
			get_datetime(e.timestamp)
			for e in frappe.get_all("Machine Event", {"machine": "T-REC"}, ["timestamp"])
		]
		for stamp in stamps:
			self.assertLess(abs((stamp - before).total_seconds()), 120, stamp)
		last_seen = get_datetime(frappe.db.get_value("Machine", "T-REC", "last_seen"))
		self.assertLess(abs((last_seen - before).total_seconds()), 120)

	def test_alarm_marks_the_machine_down_and_text_codes_are_kept(self):
		record_event({"machine": "rec-1", "type": "Alarm", "code": "E42", "timestamp": "2026-10-20 08:00:00"})
		self.assertEqual(frappe.db.get_value("Machine", "T-REC", "status"), "Down")
		event = frappe.get_all("Machine Event", {"machine": "T-REC"}, ["text", "value"])[0]
		self.assertEqual((event.text, event.value), ("E42", 1))
		self.assertEqual(frappe.db.count("Downtime Record", {"machine": "T-REC", "status": "Open"}), 1)

	def test_bad_processing_keeps_the_event_and_the_note(self):
		# A rollover of 0 with a reset is fine; force a processing error with a hook that raises.
		from foames.tests_helpers import extra_hooks

		with extra_hooks(foames_machine_event_handlers=["foames.foames_mes.test_api_ingest.explode"]):
			name = record_event({"machine": "rec-1", "type": "Message", "text": "boom"})
		event = frappe.get_doc("Machine Event", name)
		self.assertEqual(event.processed, 0)
		self.assertIn("handler exploded", event.processing_note)
		# The next event is processed normally.
		name = record_event({"machine": "rec-1", "type": "Message", "text": "fine"})
		self.assertEqual(frappe.db.get_value("Machine Event", name, "processed"), 1)


def explode(event, machine):
	raise RuntimeError("handler exploded")
