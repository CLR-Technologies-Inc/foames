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


"""The unit trace on a Frappe site: gateway intake, unit resolution, session links, unit fields on
machine events, a unit's trace with control limits, the report and the MCP tool."""

import frappe
from frappe.desk.query_report import run as run_report
from frappe.utils import add_to_date, get_datetime

from foames.foames_mes.api import record_event
from foames.foames_unit_trace import trace
from foames.foames_unit_trace.api import get_unit_trace, mcp_tools
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import make_machine

MACHINE = "T-UT-1"
OVEN = "T-UT-OVEN"
NOW = get_datetime("2026-12-04 12:00:00")


def entry(call_id, minutes_before_now=0, **requester):
	start = add_to_date(NOW, minutes=-minutes_before_now)
	return {
		"id": call_id,
		"call_type": "acompletion",
		"model": "small-model",
		"status": "success",
		"prompt_tokens": 100,
		"completion_tokens": 20,
		"total_tokens": 120,
		"response_cost": 0.001,
		"startTime": start.isoformat(),
		"endTime": add_to_date(start, seconds=2).isoformat(),
		"trace_id": f"trace-{call_id}",
		"session_id": requester.pop("session_id", None),
		"messages": [{"role": "user", "content": "secret prompt"}],
		"metadata": {"requester_metadata": requester},
	}


def measure(value, minutes_before_now, machine=MACHINE, **extra):
	return frappe.get_doc(
		{
			"doctype": "Machine Event",
			"machine": machine,
			"event_type": "Measurement",
			"source": "Manual",
			"measurement_name": "diameter",
			"value": value,
			"timestamp": add_to_date(NOW, minutes=-minutes_before_now),
			**extra,
		}
	).insert(ignore_permissions=True)


class TestUnitTraceSite(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		make_machine(MACHINE)
		make_machine(OVEN)
		for field, value in {
			"store_message_text": 0,
			"resolve_by_machine": 1,
			"trace_url_template": "https://traces.example.com/project/p/traces/{trace_id}",
			"baseline_days": 7,
			"minimum_baseline_readings": 20,
		}.items():
			frappe.db.set_single_value("Unit Trace Settings", field, value)

	@staticmethod
	def visit(unit_id, machine=MACHINE, start=60, end=None, unit_type="Serial"):
		return frappe.get_doc(
			{
				"doctype": "Unit Visit",
				"unit_type": unit_type,
				"unit_id": unit_id,
				"machine": machine,
				"started_on": add_to_date(NOW, minutes=-start),
				"ended_on": add_to_date(NOW, minutes=-end) if end is not None else None,
			}
		).insert(ignore_permissions=True)

	@staticmethod
	def call(call_id):
		return frappe.get_doc("AI Call Record", {"call_id": call_id})

	def test_explicit_unit_counts_cost_and_no_text(self):
		result = trace.record_ai_calls([entry("c1", foames_unit="serial:SN-1")])
		self.assertEqual(len(result["accepted"]), 1)
		doc = self.call("c1")
		self.assertEqual((doc.unit_key, doc.unit_resolution), ("serial:SN-1", "Explicit"))
		self.assertEqual((doc.total_tokens, doc.latency_ms), (120, 2000.0))
		self.assertEqual(doc.trace_url, "https://traces.example.com/project/p/traces/trace-c1")
		self.assertFalse(doc.prompt_text)

	def test_repeat_is_a_duplicate_and_bad_entries_are_reported(self):
		trace.record_ai_calls([entry("c2")])
		result = trace.record_ai_calls([entry("c2"), {"model": "x"}, entry("c3", foames_unit="SN-9")])
		self.assertEqual(result["duplicates"], ["c2"])
		self.assertEqual(len(result["rejected"]), 2)

	def test_machine_visit_resolution_and_ambiguity(self):
		self.visit("SN-2", start=30)
		self.visit("L-1", machine=OVEN, unit_type="Lot")
		self.visit("L-2", machine=OVEN, unit_type="Lot")
		trace.record_ai_calls([entry("c4", 5, foames_machine=MACHINE), entry("c5", 5, foames_machine=OVEN)])
		self.assertEqual(
			(self.call("c4").unit_key, self.call("c4").unit_resolution), ("serial:SN-2", "Machine Visit")
		)
		self.assertEqual((self.call("c5").unit_key, self.call("c5").unit_resolution), (None, "Ambiguous"))

	def test_session_link_backfills_but_never_overrides_explicit(self):
		trace.record_ai_calls(
			[entry("c6", session_id="conv-1"), entry("c7", session_id="conv-1", foames_unit="serial:SN-X")]
		)
		trace.link_session("conv-1", "Batch", "B-1")
		self.assertEqual(
			(self.call("c6").unit_key, self.call("c6").unit_resolution), ("batch:B-1", "Session")
		)
		self.assertEqual(self.call("c7").unit_key, "serial:SN-X")
		trace.record_ai_calls([entry("c8", session_id="conv-1")])
		self.assertEqual(self.call("c8").unit_resolution, "Session")

	def test_link_saved_during_intake_is_reconciled_after_commit(self):
		# The link's own backfill ran before these calls existed, as when two requests overlap.
		trace.record_ai_calls(
			[entry("c11", session_id="conv-2"), entry("c12", session_id="conv-2", foames_unit="serial:SN-Y")]
		)
		link = frappe.get_doc(
			{"doctype": "AI Session Link", "session_id": "conv-2", "unit_type": "Lot", "unit_id": "L-2"}
		)
		link.run_method("validate")
		link.db_insert()  # skips on_update, so no backfill
		self.assertNotEqual(self.call("c11").unit_resolution, "Session")
		trace.relink_sessions(["conv-2"])
		self.assertEqual(
			(self.call("c11").unit_key, self.call("c11").unit_resolution), ("lot:L-2", "Session")
		)
		self.assertEqual(self.call("c12").unit_resolution, "Explicit")

	def test_open_visit_twice_is_refused(self):
		self.visit("SN-3")
		with self.assertRaises(frappe.ValidationError):
			self.visit("SN-3")

	def test_machine_event_names_its_unit(self):
		name = record_event(
			{
				"machine": MACHINE,
				"type": "Measurement",
				"name": "diameter",
				"value": 10,
				"foames_unit": "lot:L-9",
				"unit": "mm",
			}
		)
		self.assertEqual(frappe.db.get_value("Machine Event", name, "unit_key"), "lot:L-9")

	def test_unit_trace_judges_readings_against_machine_history(self):
		for i in range(30):  # a day ago: the machine's normal behaviour
			measure(10.0 if i % 2 else 10.2, 24 * 60 + 30 - i)
		self.visit("SN-4", start=20, end=10)
		self.visit("SN-5", start=10)
		measure(10.1, 15)  # SN-4, by visit
		measure(13.0, 12)  # SN-4, by visit, beyond the limits
		measure(10.1, 11, unit_type="Serial", unit_id="SN-5")  # names SN-5, during SN-4's visit
		measure(10.1, 5)  # SN-5, by visit
		trace.record_ai_calls([entry("c9", 14, foames_unit="serial:SN-4")])
		result = get_unit_trace(unit="serial:SN-4")
		ledger = result["ledger"]
		self.assertEqual((ledger["ai"]["calls"], ledger["readings"], ledger["out_of_control"]), (1, 2, 1))
		self.assertEqual(ledger["measurements"][0]["verdict"], "Out of control")
		# SN-5: the reading that names it, and the one taken while it was on the machine.
		self.assertEqual(get_unit_trace(unit_type="Serial", unit_id="SN-5")["ledger"]["readings"], 2)

	def test_report_and_mcp_tool(self):
		trace.record_ai_calls([entry("c10", foames_unit="serial:SN-6")])
		report = run_report(
			"Unit Trace", {"from_date": "2026-12-01", "to_date": "2026-12-04", "include_measurements": 1}
		)
		rows = [r for r in report["result"] if isinstance(r, dict) and r.get("unit_key") == "serial:SN-6"]
		self.assertEqual(len(rows), 1)
		self.assertEqual((rows[0]["ai_calls"], rows[0]["total_tokens"]), (1, 120))
		self.assertEqual(rows[0]["measurements"], "Complete")
		self.assertEqual([t.name for t in mcp_tools()], ["foames_get_unit_trace"])
