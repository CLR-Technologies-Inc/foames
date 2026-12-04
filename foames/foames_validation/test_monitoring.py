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

"""Monitoring periods on a Frappe site: manual samples, machine-data samples with capability,
review rules and the daily check."""

import frappe
from frappe.utils import add_days, add_to_date, get_datetime, nowdate

from foames.foames_validation import monitoring as mon
from foames.foames_validation.tasks import check_monitoring_periods
from foames.foames_validation.test_validation import MACHINE, measure, normal
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import as_user, make_machine, make_user

QA = "mon-qa@example.com"


def make_period(**values):
	doc = {
		"doctype": "Monitoring Period",
		"title": "Filler weight after PQ",
		"machine": MACHINE,
		"start_date": add_days(nowdate(), -10),
		"end_date": add_days(nowdate(), 20),
		"basis": mon.FIXED,
		"fixed_count": 10,
		"owner_user": "Administrator",
	}
	doc.update(values)
	return frappe.get_doc(doc).insert()


class TestMonitoringPeriods(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		make_machine(MACHINE)
		make_user(QA, "FoaMES Quality")

	def test_manual_samples_and_review(self):
		period = make_period(samples=[{"sampled_on": nowdate(), "quantity": 6, "reference": "Lot 1"}])
		self.assertEqual(period.sample_target, 10)
		self.assertEqual(period.status, mon.IN_PROGRESS)
		self.assertEqual(period.progress, 60)
		period.append("samples", {"sampled_on": nowdate(), "quantity": 4, "reference": "Lot 2"})
		period.conclusion = "Ten lots without failure"
		period.save()
		self.assertEqual(period.status, mon.TARGET_MET)
		with self.assertRaises(frappe.ValidationError):
			period.submit()  # the owner cannot review
		period.reload()
		with as_user(QA):
			period.submit()
		self.assertEqual(period.outcome, mon.TARGET_MET)
		self.assertEqual(period.reviewed_by, QA)

	def test_open_period_cannot_be_closed(self):
		period = make_period(conclusion="x")
		with as_user(QA), self.assertRaises(frappe.ValidationError):
			period.submit()

	def test_iso_and_success_run_targets(self):
		self.assertEqual(make_period(basis=mon.ISO_2859, lot_size=1000).sample_target, 80)
		self.assertEqual(
			make_period(basis=mon.SUCCESS_RUN, reliability=0.95, confidence=0.95).sample_target, 59
		)

	def test_machine_data_counts_and_capability(self):
		start = get_datetime(add_days(nowdate(), -5))
		measure(normal(40, 10.0, 0.05), name="mon weight", start=add_to_date(start, hours=1))
		period = make_period(
			source="Machine Data",
			measurement="mon weight",
			lower_limit=9.5,
			upper_limit=10.5,
			min_ppk=1.33,
			fixed_count=30,
		)
		self.assertEqual(period.sampled_count, 40)
		self.assertEqual(period.failure_count, 0)
		self.assertEqual(period.status, mon.TARGET_MET)
		self.assertIn("Ppk", period.capability_summary)

	def test_daily_check(self):
		period = make_period(samples=[{"sampled_on": nowdate(), "quantity": 5, "failures": 1}])
		self.assertEqual(period.status, mon.FAILED)
		check_monitoring_periods()
		self.assertTrue(
			frappe.db.exists("Agent Suggestion", {"rule_key": f"monitoring:failed:{period.name}"})
		)
