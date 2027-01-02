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

import json
from unittest.mock import patch

import frappe
from frappe.utils import get_datetime

from foames.foames_mes.api import record_events
from foames.foames_mes.doctype.oee_period.test_oee_period import make_machine
from foames.foames_process_mining import api
from foames.foames_process_mining.discovery import discover_dfg
from foames.foames_process_mining.extractors import (
	MAX_EVENT_LOG_BYTES,
	MAX_EXPORT_BYTES,
	MAX_QUERY_ROWS,
	ExtractionBudget,
	ensure_export_size,
	machine_state_events,
)
from foames.tests_compat import IntegrationTestCase


class TestProcessEventLog(IntegrationTestCase):
	def setUp(self):
		# A machine of its own per test, so records another test left behind cannot change the counts.
		self.machine = "T-PM-" + frappe.generate_hash(length=6).upper()
		make_machine(self.machine)
		m = self.machine
		record_events(
			[
				{"machine": m, "type": "State", "state": "Setup", "timestamp": "2026-10-21T08:00:00"},
				{"machine": m, "type": "State", "state": "Running", "timestamp": "2026-10-21T08:20:00"},
				{"machine": m, "type": "State", "state": "Down", "timestamp": "2026-10-21T10:00:00"},
				{"machine": m, "type": "State", "state": "Running", "timestamp": "2026-10-21T10:15:00"},
				{"machine": m, "type": "State", "state": "Idle", "timestamp": "2026-10-21T16:00:00"},
			]
		)

	def own(self, log):
		"""Only the events on this test's machine."""
		return log.filter(lambda e: self.machine in e.objects.get("machine", []))

	@staticmethod
	def make_log(**values):
		doc = frappe.get_doc(
			{
				"doctype": "Process Event Log",
				"title": "Test log",
				"from_time": "2026-10-21 00:00:00",
				"to_time": "2026-10-22 00:00:00",
				**values,
			}
		).insert()
		doc.extract()
		return doc

	def test_extracts_machine_states_and_downtime(self):
		doc = self.make_log()
		self.assertEqual(doc.status, "Extracted")
		log = self.own(doc.load())
		case = f"{self.machine}:2026-10-21"
		self.assertEqual(log.case_ids(), [case, *[c for c in log.case_ids() if c != case]])
		states = [e.activity for e in log if e.case_id == case]
		self.assertEqual(states, ["Setup", "Running", "Down", "Running", "Idle"])
		# The Down state opened and closed a Downtime Record, which is its own trace.
		downtime = [e for e in log if "downtime" in e.objects]
		self.assertEqual([e.lifecycle for e in downtime], ["start", "complete"])
		self.assertEqual(log.summary()["cases"], 2)

	def test_discover_and_export(self):
		doc = self.make_log()
		result = doc.discover()
		edges = {(e["from"], e["to"]): e["count"] for e in result["dfg"]["edges"]}
		self.assertGreaterEqual(edges[("Running", "Down")], 1)
		self.assertGreaterEqual(edges[("Running", "Idle")], 1)
		self.assertIn("digraph", result["dot"])
		dfg = discover_dfg(self.own(doc.load()))
		self.assertEqual(dfg.edges[("Running", "Down")], 1)
		self.assertEqual(dfg.start_activities["Setup"], 1)
		url = doc.export_file("xes")
		self.assertTrue(url.endswith(".xes"))
		self.assertTrue(frappe.db.exists("File", {"attached_to_name": doc.name}))
		self.assertIn("eventTypes", api.export(event_log=doc.name, fmt="ocel"))
		isa95 = json.loads(api.export(event_log=doc.name, fmt="ocel", vocabulary="isa95"))
		self.assertIn("Equipment", {t["name"] for t in isa95["objectTypes"]})
		self.assertNotIn("machine", {t["name"] for t in isa95["objectTypes"]})
		with self.assertRaises(frappe.ValidationError):
			api.export(event_log=doc.name, vocabulary="b2mml")

	def test_conformance_against_sequence_via_api(self):
		doc = self.make_log()
		report = api.check_conformance(model='["Setup", "Running", "Idle"]', event_log=doc.name)
		self.assertGreaterEqual(report["cases"], 2)  # at least this machine-day and its downtime record
		deviating = {t["case_id"] for t in report["traces"]}
		self.assertIn(f"{self.machine}:2026-10-21", deviating)  # Down is not in the sequence at all
		self.assertGreaterEqual(report["deviation_counts"].get("unknown_activity", 0), 1)

	def test_api_builds_a_log_without_a_record(self):
		summary = api.summary(since="2026-10-21 00:00:00", until="2026-10-22 00:00:00")
		self.assertGreaterEqual(summary["events"], 5)
		result = api.discover(since="2026-10-21 00:00:00", until="2026-10-22 00:00:00", dot=1)
		self.assertIn("dot", result)

	def test_live_api_requires_a_bounded_window(self):
		with self.assertRaises(frappe.ValidationError):
			api.summary()
		with self.assertRaises(frappe.ValidationError):
			api.summary(since="2026-10-01 00:00:00", until="2026-11-02 00:00:00")

	def test_machine_event_query_has_a_row_ceiling(self):
		budget = ExtractionBudget()
		with patch.object(frappe, "get_all", return_value=[]) as get_all:
			events = list(
				machine_state_events(
					get_datetime("2026-10-21 00:00:00"),
					get_datetime("2026-10-22 00:00:00"),
					budget=budget,
				)
			)
		self.assertEqual(events, [])
		self.assertEqual(get_all.call_args.kwargs["limit_page_length"], MAX_QUERY_ROWS + 1)

	def test_saved_and_export_payloads_have_byte_ceilings(self):
		doc = frappe.new_doc("Process Event Log")
		doc.title = "Oversized"
		doc.event_count = 1
		doc.events_json = "x" * (MAX_EVENT_LOG_BYTES + 1)
		with self.assertRaises(frappe.ValidationError):
			doc.load()
		with self.assertRaises(frappe.ValidationError):
			ensure_export_size("x" * (MAX_EXPORT_BYTES + 1))

	def test_rejects_inverted_window(self):
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					"doctype": "Process Event Log",
					"title": "Bad",
					"from_time": "2026-10-22 00:00:00",
					"to_time": "2026-10-21 00:00:00",
				}
			).insert()
