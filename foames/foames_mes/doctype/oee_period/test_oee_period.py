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

import frappe

from foames.foames_mes.api import record_events, run_suggestion_rules
from foames.foames_mes.doctype.oee_period.oee_period import compute_daily_oee, get_oee
from foames.tests_compat import IntegrationTestCase


def make_machine(code="T-PRESS", **overrides):
	if frappe.db.exists("Machine", code):
		return frappe.get_doc("Machine", code)
	values = {"doctype": "Machine", "code": code, "counter_rollover": 0}
	values.update(overrides)
	return frappe.get_doc(values).insert()


class TestOEEPeriod(IntegrationTestCase):
	@staticmethod
	def setUp():
		make_machine("T-OEE", ideal_cycle_seconds=60, scheduled_minutes_per_day=480, shift_start="06:00:00")
		if not frappe.db.exists("Downtime Reason", "T-PM"):
			frappe.get_doc({"doctype": "Downtime Reason", "code": "T-PM", "category": "Planned"}).insert()

	def test_period_from_events_and_downtime(self):
		# 08:00 running, 10:00 down (planned maintenance), 10:30 running, 12:00 idle; counts 0 -> 120 -> 200.
		record_events(
			[
				{"machine": "T-OEE", "type": "State", "state": "Running", "timestamp": "2026-10-20T08:00:00"},
				{"machine": "T-OEE", "type": "Count", "value": 0, "timestamp": "2026-10-20T08:00:00"},
				{"machine": "T-OEE", "type": "Count", "value": 120, "timestamp": "2026-10-20T10:00:00"},
				{"machine": "T-OEE", "type": "State", "state": "Down", "timestamp": "2026-10-20T10:00:00"},
				{"machine": "T-OEE", "type": "State", "state": "Running", "timestamp": "2026-10-20T10:30:00"},
				{"machine": "T-OEE", "type": "Count", "value": 200, "timestamp": "2026-10-20T12:00:00"},
				{
					"machine": "T-OEE",
					"type": "Count",
					"counter": "scrap",
					"value": 0,
					"timestamp": "2026-10-20T08:00:00",
				},
				{
					"machine": "T-OEE",
					"type": "Count",
					"counter": "scrap",
					"value": 10,
					"timestamp": "2026-10-20T12:00:00",
				},
				{"machine": "T-OEE", "type": "State", "state": "Idle", "timestamp": "2026-10-20T12:00:00"},
			]
		)
		dt = frappe.db.get_value("Downtime Record", {"machine": "T-OEE", "status": "Closed"}, "name")
		frappe.db.set_value("Downtime Record", dt, "reason", "T-PM")
		result = get_oee("T-OEE", "2026-10-20 08:00:00", "2026-10-20 13:00:00", planned_minutes=300)
		self.assertAlmostEqual(result["run_minutes"], 210)
		self.assertAlmostEqual(result["availability"], 210 / 270 * 100, places=3)
		# 60 s ideal over 210 run minutes allows 210 pieces; 200 good + 10 scrap were made, so
		# performance is 100 percent (scrap counts as output; quality is where it is lost).
		self.assertAlmostEqual(result["performance"], 100.0, places=3)
		# Quality is good over everything made: 200 good of 210 pieces.
		self.assertAlmostEqual(result["quality"], 200 / 210 * 100, places=3)
		self.assertEqual((result["good_count"], result["scrap_count"]), (200, 10))
		self.assertAlmostEqual(result["unknown_minutes"], 0)

	def test_manual_downtime_counts_in_the_ledger(self):
		# The machine reported Running at 08:00 and nothing else; an operator records a 09:00-10:00 stoppage.
		record_events(
			[{"machine": "T-OEE", "type": "State", "state": "Running", "timestamp": "2026-10-22T08:00:00"}]
		)
		frappe.get_doc(
			{
				"doctype": "Downtime Record",
				"machine": "T-OEE",
				"start_time": "2026-10-22 09:00:00",
				"end_time": "2026-10-22 10:00:00",
				"source": "Manual",
			}
		).insert()
		result = get_oee("T-OEE", "2026-10-22 08:00:00", "2026-10-22 12:00:00", planned_minutes=240)
		self.assertAlmostEqual(result["run_minutes"], 180)
		self.assertAlmostEqual(result["availability"], 75, places=3)
		# With a planned reason the same hour leaves the availability base instead.
		frappe.db.set_value("Downtime Record", {"machine": "T-OEE", "source": "Manual"}, "reason", "T-PM")
		result = get_oee("T-OEE", "2026-10-22 08:00:00", "2026-10-22 12:00:00", planned_minutes=240)
		self.assertAlmostEqual(result["availability"], 100, places=3)

	def test_stale_machine_gets_an_unknown_event_and_loses_run_time(self):
		from frappe.utils import add_to_date, get_datetime, now_datetime

		from foames.foames_mes.tasks import mark_stale_machines_unknown

		now = now_datetime().replace(microsecond=0)
		two_hours_ago = add_to_date(now, hours=-2)
		record_events(
			[
				{
					"machine": "T-OEE",
					"type": "State",
					"state": "Running",
					"timestamp": two_hours_ago.isoformat(),
				}
			]
		)
		self.assertEqual(frappe.db.get_value("Machine", "T-OEE", "status"), "Running")
		self.assertEqual(get_datetime(frappe.db.get_value("Machine", "T-OEE", "last_seen")), two_hours_ago)
		self.assertIn("T-OEE", mark_stale_machines_unknown())
		events = frappe.get_all(
			"Machine Event",
			filters={"machine": "T-OEE", "source": "System", "event_type": "State"},
			fields=["name", "state", "timestamp"],
		)
		self.assertEqual(len(events), 1, events)
		event = events[0]
		self.assertEqual(event.state, "Unknown")
		minutes = frappe.db.get_single_value("Machine Data Settings", "stale_after_minutes") or 15
		self.assertEqual(get_datetime(event.timestamp), add_to_date(two_hours_ago, minutes=minutes))
		self.assertEqual(frappe.db.get_value("Machine", "T-OEE", "status"), "Unknown")
		# A machine already Unknown is not marked again.
		self.assertNotIn("T-OEE", mark_stale_machines_unknown())
		result = get_oee("T-OEE", two_hours_ago, now, planned_minutes=120)
		self.assertAlmostEqual(result["run_minutes"], minutes, places=3)
		self.assertAlmostEqual(result["unknown_minutes"], 120 - minutes, places=3)

	def test_daily_task_waits_for_a_window_to_end(self):
		from frappe.utils import add_days, getdate, now_datetime

		make_machine("T-NIGHT", scheduled_minutes_per_day=480, shift_start="22:00:00")
		today = getdate(now_datetime())
		# Today's night shift ends tomorrow morning: nothing is created for it yet.
		self.assertFalse(any("T-NIGHT" in n for n in compute_daily_oee(today)))
		# The default run looks two days back, so the shift that ended yesterday morning is created.
		created = compute_daily_oee()
		expected = f"OEE-T-NIGHT-{add_days(today, -2)} 22:00:00"
		self.assertIn(expected, created)

	def test_daily_task_creates_one_period_per_machine(self):
		created = compute_daily_oee("2026-10-21")
		self.assertTrue(any("T-OEE" in n for n in created))
		self.assertEqual(compute_daily_oee("2026-10-21"), [])
		doc = frappe.get_doc("OEE Period", created[0]) if "T-OEE" in created[0] else None
		if doc:
			self.assertEqual(doc.planned_minutes, 480)
			self.assertEqual(str(doc.from_time), "2026-10-21 06:00:00")
			self.assertEqual(str(doc.to_time), "2026-10-21 14:00:00")
			self.assertAlmostEqual(doc.unknown_minutes, 480)  # no signal at all that shift


class TestSuggestions(IntegrationTestCase):
	def test_rules_raise_once_and_external_agents_can_post(self):
		from foames.foames_mes.api import post_suggestion

		make_machine("T-SUG", status="Unknown")
		name = post_suggestion(
			"Check the chiller",
			"Downtime",
			"Chiller trips every afternoon.",
			agent="plant-agent",
			reference_doctype="Machine",
			reference_name="T-SUG",
			rule_key="ext:chiller",
		)
		self.assertTrue(name)
		self.assertEqual(
			post_suggestion(
				"Check the chiller", "Downtime", "again", agent="plant-agent", rule_key="ext:chiller"
			),
			name,
		)
		doc = frappe.get_doc("Agent Suggestion", name)
		self.assertEqual((doc.agent, doc.status), ("plant-agent", "Open"))
		doc.status = "Accepted"
		doc.save()
		self.assertTrue(doc.resolved_on)
		# The same finding after resolution reopens the suggestion instead of being swallowed.
		self.assertEqual(
			post_suggestion(
				"Check the chiller", "Downtime", "tripped again", agent="plant-agent", rule_key="ext:chiller"
			),
			name,
		)
		doc.reload()
		self.assertEqual((doc.status, doc.resolved_on, doc.suggestion), ("Open", None, "tripped again"))
		self.assertIsInstance(run_suggestion_rules(), list)
