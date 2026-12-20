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

"""Saved-log API and permissions on real Frappe v15/v16 sites."""

import json
from unittest.mock import patch

import frappe
from frappe.permissions import add_user_permission

from foames.foames_process_mining import api
from foames.foames_process_mining.doctype.process_event_log.process_event_log import ProcessEventLog
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import as_user, make_user


class TestProcessComparison(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.previous_user = frappe.session.user
		frappe.set_user("Administrator")
		self.before = self.make_log("2026-01-01", "baseline", 10)
		self.after = self.make_log("2026-01-02", "after", 5)
		self.args = {
			"baseline_event_log": self.before.name,
			"after_event_log": self.after.name,
			"baseline_since": "2026-01-01T00:00:00Z",
			"baseline_until": "2026-01-01T01:00:00Z",
			"after_since": "2026-01-02T00:00:00Z",
			"after_until": "2026-01-02T01:00:00Z",
			"start_activity": "Cut",
			"completion_activity": "Pack",
			"cohort_attribute": "product",
		}

	def tearDown(self):
		frappe.set_user(self.previous_user)
		super().tearDown()

	@staticmethod
	def make_log(date, case, minutes):
		rows = [
			{
				"case_id": case,
				"activity": "Cut",
				"lifecycle": "start",
				"timestamp": date + "T00:00:00Z",
				"attributes": {"product": "A"},
			},
			{
				"case_id": case,
				"activity": "Pack",
				"lifecycle": "complete",
				"timestamp": date + f"T00:{minutes:02d}:00Z",
				"attributes": {"product": "A"},
			},
		]
		return frappe.get_doc(
			{
				"doctype": "Process Event Log",
				"title": "Comparison test",
				"from_time": date + " 00:00:00",
				"to_time": date + " 01:00:00",
				"status": "Extracted",
				"events_json": json.dumps(rows),
			}
		).insert()

	def test_reads_saved_payloads_without_modifying_records(self):
		def stored(doc):
			return frappe.db.get_value(
				"Process Event Log", doc.name, ["modified", "events_json"], as_dict=True
			)

		original = [stored(doc) for doc in (self.before, self.after)]
		result = api.compare_periods(**self.args)
		self.assertEqual(result["aggregate_changes"]["median_cycle_seconds"]["difference"], -300)
		self.assertEqual(result["baseline"]["completed_cases_per_hour"], 1)
		self.assertIsNone(result["causal_effect"])
		for index, doc in enumerate((self.before, self.after)):
			self.assertEqual(stored(doc), original[index])

	def test_guest_cannot_read_or_load_saved_logs(self):
		frappe.set_user("Guest")
		with patch.object(ProcessEventLog, "load") as load:
			with self.assertRaises(frappe.PermissionError):
				api.compare_periods(**self.args)
			load.assert_not_called()

	def test_denied_second_document_prevents_loading_either_log(self):
		original_check = ProcessEventLog.check_permission
		denied = self.after.name

		def check_permission(doc, permission):
			if doc.name == denied:
				raise frappe.PermissionError("Comparison test denies this document")
			return original_check(doc, permission)

		with (
			patch.object(ProcessEventLog, "check_permission", check_permission),
			patch.object(ProcessEventLog, "load") as load,
		):
			with self.assertRaises(frappe.PermissionError):
				api.compare_periods(**self.args)
			load.assert_not_called()

	def test_real_user_permission_on_one_log_denies_the_other_before_loading(self):
		reader = "foames-comparison-reader@example.com"
		make_user(reader, "FoaMES Engineer")
		frappe.db.delete("User Permission", {"user": reader})
		add_user_permission("Process Event Log", self.before.name, reader)
		frappe.clear_cache(user=reader)
		try:
			with as_user(reader), patch.object(ProcessEventLog, "load") as load:
				self.assertTrue(frappe.has_permission("Process Event Log", "read", self.before.name))
				self.assertFalse(frappe.has_permission("Process Event Log", "read", self.after.name))
				with self.assertRaises(frappe.PermissionError):
					api.compare_periods(**self.args)
				load.assert_not_called()
		finally:
			frappe.db.delete("User Permission", {"user": reader})
			frappe.clear_cache(user=reader)

	def test_saved_log_apis_enforce_record_scope_and_preserve_allowed_reads(self):
		reader = "foames-process-mining-reader@example.com"
		make_user(reader, "FoaMES Engineer")
		frappe.db.delete("User Permission", {"user": reader})
		add_user_permission("Process Event Log", self.before.name, reader)
		frappe.clear_cache(user=reader)
		requests = {
			"summary": lambda: api.summary(event_log=self.after.name),
			"events": lambda: api.events(event_log=self.after.name),
			"discover": lambda: api.discover(event_log=self.after.name),
			"check_conformance": lambda: api.check_conformance(
				model='["Cut", "Pack"]', event_log=self.after.name
			),
			"export": lambda: api.export(event_log=self.after.name),
		}
		try:
			with as_user(reader):
				self.assertEqual(api.summary(event_log=self.before.name)["events"], 2)
				self.assertEqual(len(api.events(event_log=self.before.name)), 2)
				self.assertIn("dfg", api.discover(event_log=self.before.name))
				self.assertEqual(
					api.check_conformance(model='["Cut", "Pack"]', event_log=self.before.name)["cases"],
					1,
				)
				self.assertIn("<log", api.export(event_log=self.before.name))
				for method, request in requests.items():
					with self.subTest(method=method), patch.object(ProcessEventLog, "load") as load:
						with self.assertRaises(frappe.PermissionError):
							request()
						load.assert_not_called()
		finally:
			frappe.db.delete("User Permission", {"user": reader})
			frappe.clear_cache(user=reader)

	def test_unreadable_oversized_log_reports_no_access_before_its_size(self):
		reader = "foames-process-mining-size-reader@example.com"
		make_user(reader, "FoaMES Engineer")
		frappe.db.delete("User Permission", {"user": reader})
		add_user_permission("Process Event Log", self.before.name, reader)
		frappe.db.set_value("Process Event Log", self.after.name, "event_count", api.MAX_EVENTS + 1)
		frappe.clear_cache(user=reader)
		try:
			with as_user(reader), self.assertRaises(frappe.PermissionError):
				api.summary(event_log=self.after.name)
		finally:
			frappe.db.delete("User Permission", {"user": reader})
			frappe.clear_cache(user=reader)

	def test_reference_log_paths_deny_a_restricted_model_before_loading_it(self):
		reader = "foames-process-model-reader@example.com"
		make_user(reader, "FoaMES Engineer")
		frappe.db.delete("User Permission", {"user": reader})
		add_user_permission("Process Event Log", self.before.name, reader)
		frappe.clear_cache(user=reader)
		loaded = []
		original_load = ProcessEventLog.load

		def load(doc):
			loaded.append(doc.name)
			return original_load(doc)

		try:
			with as_user(reader), patch.object(ProcessEventLog, "load", load):
				with self.assertRaises(frappe.PermissionError):
					api.check_conformance(model=self.after.name, event_log=self.before.name)
				self.assertEqual(loaded, [self.before.name])
				loaded.clear()
				with self.assertRaises(frappe.PermissionError):
					self.before.check_against(self.after.name)
				self.assertEqual(loaded, [])
		finally:
			frappe.db.delete("User Permission", {"user": reader})
			frappe.clear_cache(user=reader)

	def test_uncovered_observation_window_is_rejected(self):
		with patch.object(ProcessEventLog, "load") as load:
			with self.assertRaises(frappe.ValidationError):
				api.compare_periods(**{**self.args, "after_until": "2026-01-02T02:00:00Z"})
			load.assert_not_called()
