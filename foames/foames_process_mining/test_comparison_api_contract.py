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

"""API orchestration with stand-in documents; real-site permission tests live by the DocType.

For offline execution use PYTHONPATH=benchmarks/foames_bench/stubs:. on POSIX, or its Windows
semicolon equivalent. These tests do not establish that Frappe's permission engine works.
"""

import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import frappe

from foames.foames_process_mining.eventlog import EventLog

try:
	from foames.foames_process_mining import api
except ModuleNotFoundError as exc:
	if exc.name != "frappe.utils":
		raise
	# The benchmark stub intentionally lacks site-side extraction utilities. Load the real API
	# in a private module with an extractor that must never be called by this saved-log method.
	extractor = ModuleType("foames.foames_process_mining.extractors")
	extractor.MAX_EVENTS = 10_000
	extractor.build_event_log = Mock(side_effect=AssertionError("Comparison must not extract live records"))

	def event_log_for_user(log):
		return log

	extractor.event_log_for_user = event_log_for_user
	extractor.ensure_export_size = Mock()
	spec = importlib.util.spec_from_file_location(
		"_comparison_api_contract", Path(__file__).with_name("api.py")
	)
	api = importlib.util.module_from_spec(spec)
	with patch.dict(sys.modules, {"foames.foames_process_mining.extractors": extractor}):
		spec.loader.exec_module(api)


class InvalidComparison(ValueError):
	pass


class TestComparisonAPIContract(unittest.TestCase):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self.checked = None
		self.docs = None
		self.args = None
		self.permissions = None
		self.get_doc = None
		self.throw = None
		self.scope = None

	def setUp(self):
		self.checked = []
		self.docs = {}
		for name, date in (("baseline", "2026-01-01"), ("after", "2026-01-02")):
			self.docs[name] = SimpleNamespace(
				name=name,
				status="Extracted",
				from_time=date + "T00:00:00Z",
				to_time=date + "T02:00:00Z",
				check_permission=Mock(side_effect=lambda permission, name=name: self.checked.append(name)),
				load=Mock(side_effect=self.load),
			)
		self.args = {
			"baseline_event_log": "baseline",
			"after_event_log": "after",
			"baseline_since": "2026-01-01T00:00:00Z",
			"baseline_until": "2026-01-01T01:00:00Z",
			"after_since": "2026-01-02T00:00:00Z",
			"after_until": "2026-01-02T01:00:00Z",
			"start_activity": "Cut",
			"completion_activity": "Pack",
			"cohort_attribute": "product",
		}
		self.permissions = patch.object(frappe, "has_permission", create=True, return_value=True)
		self.get_doc = patch.object(frappe, "get_doc", side_effect=lambda doctype, name: self.docs[name])
		self.throw = patch.object(frappe, "throw", side_effect=InvalidComparison)
		# Machine scoping of the loaded logs has its own site tests; keep this contract to the
		# document checks so a real site's permission calls do not count here.
		self.scope = patch.object(api, "event_log_for_user", side_effect=lambda log: log)
		for context in (self.permissions, self.get_doc, self.throw, self.scope):
			context.start()
			self.addCleanup(context.stop)

	def load(self):
		self.assertEqual(self.checked, ["baseline", "after"])
		return EventLog()

	def test_both_document_permissions_precede_every_payload_load(self):
		result = api.compare_periods(**self.args)
		self.assertEqual(result["event_logs"], {"baseline": "baseline", "after": "after"})
		for doc in self.docs.values():
			doc.check_permission.assert_called_once_with("read")
			doc.load.assert_called_once_with()
		frappe.has_permission.assert_called_once_with("Process Event Log", "read", throw=True)

	def test_real_comparison_arithmetic_flows_through_saved_log_api(self):
		for name, date, minutes in (("baseline", "2026-01-01", 10), ("after", "2026-01-02", 5)):
			log = EventLog.from_dicts(
				[
					{
						"case_id": name,
						"activity": "Cut",
						"lifecycle": "start",
						"timestamp": date + "T00:00:00Z",
						"attributes": {"product": "A"},
					},
					{
						"case_id": name,
						"activity": "Pack",
						"timestamp": date + f"T00:{minutes:02d}:00Z",
						"attributes": {"product": "A"},
					},
				]
			)

			def load(log=log):
				self.assertEqual(self.checked, ["baseline", "after"])
				return log

			self.docs[name].load.side_effect = load
		result = api.compare_periods(**self.args)
		self.assertEqual(result["aggregate_changes"]["median_cycle_seconds"]["difference"], -300)
		self.assertEqual(result["baseline"]["completed_cases_per_hour"], 1)
		self.assertEqual(result["after"]["completed_cases_per_hour"], 1)

	def test_denied_second_document_never_loads_either_event_payload(self):
		self.docs["after"].check_permission.side_effect = PermissionError("restricted")
		with self.assertRaises(PermissionError):
			api.compare_periods(**self.args)
		self.assert_no_loads()

	def test_denied_type_permission_never_fetches_documents(self):
		frappe.has_permission.side_effect = PermissionError("no read role")
		with self.assertRaises(PermissionError):
			api.compare_periods(**self.args)
		frappe.get_doc.assert_not_called()
		self.assert_no_loads()

	def test_window_outside_extraction_and_unextracted_log_fail_before_load(self):
		with self.assertRaises(InvalidComparison):
			api.compare_periods(**{**self.args, "after_until": "2026-01-02T03:00:00Z"})
		self.assert_no_loads()
		self.docs["after"].status = "Draft"
		with self.assertRaises(InvalidComparison):
			api.compare_periods(**self.args)
		self.assert_no_loads()

	def test_invalid_timestamp_is_a_validation_failure(self):
		with self.assertRaises(InvalidComparison):
			api.compare_periods(**{**self.args, "baseline_since": "bad timestamp"})
		self.assert_no_loads()

	def assert_no_loads(self):
		for doc in self.docs.values():
			doc.load.assert_not_called()


if __name__ == "__main__":
	unittest.main()
