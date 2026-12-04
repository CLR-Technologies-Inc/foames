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

"""The deviation register on a Frappe site: closure rules, concessions and their uses, CAPA
effectiveness, deviations raised from validation executions, the daily check and the report."""

import frappe
from frappe.utils import add_days, nowdate

from foames.foames_validation import deviations as dv
from foames.foames_validation import qualification as q
from foames.foames_validation.deviation_api import get_deviation_summary
from foames.foames_validation.doctype.concession.concession import record_use
from foames.foames_validation.report.deviation_review.deviation_review import execute as review
from foames.foames_validation.tasks import check_deviations
from foames.foames_validation.test_validation import (
	MACHINE,
	OPERATOR,
	criterion,
	make_execution,
	make_protocol,
)
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import as_user, make_machine, make_user

QA = "dev-qa@example.com"


def make_deviation(**values):
	doc = {
		"doctype": "Deviation",
		"title": "Seal temperature low",
		"classification": dv.MINOR,
		"category": "Process",
		"machine": MACHINE,
		"description": "Seal bar read 5 degrees under set point for 10 minutes",
	}
	doc.update(values)
	return frappe.get_doc(doc).insert()


def make_concession(**values):
	doc = {
		"doctype": "Concession",
		"title": "Alternate gasket",
		"machine": MACHINE,
		"valid_from": nowdate(),
		"valid_until": add_days(nowdate(), 10),
		"scope": "Filler gaskets",
		"requirement": "Gasket part 123 rev C",
		"justification": "Same material and rating",
		"limit_quantity": 1,
		"quantity_limit": 50,
		"requested_by": OPERATOR,
	}
	doc.update(values)
	return frappe.get_doc(doc).insert()


class TestDeviations(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		make_machine(MACHINE)
		make_user(OPERATOR, "FoaMES Operator")
		make_user(QA, "FoaMES Quality")

	def test_close_needs_a_different_person_and_the_rules(self):
		with as_user(OPERATOR):
			doc = make_deviation()
		self.assertEqual(doc.raised_by, OPERATOR)
		self.assertTrue(doc.due_on)
		self.assertIn("impact assessment", doc.open_items)
		doc.impact_assessment = "Seals checked; none open"
		doc.disposition = dv.ACCEPT
		doc.status = dv.PENDING_APPROVAL
		doc.save()
		self.assertFalse(doc.open_items)
		doc.status = dv.CLOSED
		with as_user(OPERATOR), self.assertRaises(frappe.ValidationError):
			doc.save()
		doc.reload()
		doc.status = dv.CLOSED
		with as_user(QA):
			doc.save()
		self.assertEqual(doc.closed_by, QA)
		doc.status = dv.OPEN
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_major_deviation_needs_a_capa(self):
		doc = make_deviation(
			classification=dv.MAJOR,
			impact_assessment="Two lots affected",
			disposition=dv.REJECT,
			root_cause="Heater cartridge failing",
			raised_by=OPERATOR,
		)
		doc.status = dv.PENDING_APPROVAL
		doc.save()
		self.assertIn("CAPA", doc.open_items)
		from foames.foames_validation.doctype.deviation.deviation import make_capa

		capa = make_capa(doc.name)
		doc.reload()
		self.assertEqual(doc.capa, capa)
		doc.status = dv.CLOSED
		with as_user(QA):
			doc.save()
		self.assertEqual(doc.status, dv.CLOSED)

	def test_concession_approval_and_use(self):
		con = make_concession()
		with as_user(OPERATOR), self.assertRaises(frappe.PermissionError):
			con.submit()
		con.reload()
		con.submit()
		self.assertEqual(con.approved_by, "Administrator")
		self.assertEqual(frappe.db.get_value("Concession", con.name, "status"), dv.ACTIVE)
		self.assertEqual(record_use(con.name, 30)["quantity_used"], 30)
		with self.assertRaises(frappe.ValidationError):
			record_use(con.name, 30)
		self.assertEqual(record_use(con.name, 20)["status"], dv.EXHAUSTED)

	def test_requester_cannot_approve_own_concession(self):
		con = make_concession(requested_by="Administrator")
		with self.assertRaises(frappe.ValidationError):
			con.submit()

	def test_capa_effectiveness_check_by_someone_else(self):
		capa = frappe.get_doc(
			{
				"doctype": "CAPA",
				"title": "Replace heater cartridges",
				"owner_user": OPERATOR,
				"due_on": add_days(nowdate(), 5),
				"action_plan": "Replace on both seal bars",
			}
		).insert()
		self.assertEqual(capa.status, dv.CAPA_OPEN)
		capa.action_taken = "Replaced"
		capa.implemented_on = nowdate()
		capa.save()
		self.assertEqual(capa.status, dv.CAPA_IMPLEMENTED)
		self.assertTrue(capa.effectiveness_due)
		capa.effectiveness_result = dv.EFFECTIVE
		capa.effectiveness_evidence = "No low-temperature alarms in 30 days"
		capa.effectiveness_checked_by = OPERATOR
		with self.assertRaises(frappe.ValidationError):
			capa.save()
		# A refused save has already stamped a new modified time in memory, so start again
		# from the stored record, as a user would after the error.
		capa.reload()
		capa.effectiveness_result = dv.EFFECTIVE
		capa.effectiveness_evidence = "No low-temperature alarms in 30 days"
		capa.effectiveness_checked_by = QA
		capa.save()
		self.assertEqual(capa.status, dv.CAPA_CLOSED)

	def test_failed_validation_result_raises_a_deviation(self):
		protocol = make_protocol(criteria=[criterion("Guard interlock"), criterion("Labels fitted")])
		execution = make_execution(protocol)
		execution.results[0].checked = "Yes"
		execution.results[1].checked = "No"
		execution.results[1].deviation = "Labels on back order; temporary labels fitted"
		execution.results[1].disposition = q.ACCEPT_DEVIATION
		execution.results[1].impact_assessment = "None on function"
		execution.save()
		execution.submit()
		execution.reload()
		name = execution.results[1].deviation_record
		self.assertTrue(name)
		raised = frappe.get_doc("Deviation", name)
		self.assertEqual(raised.classification, dv.MINOR)
		self.assertEqual(raised.status, dv.PENDING_APPROVAL)
		self.assertEqual(raised.source_name, execution.name)
		self.assertEqual(raised.raised_by, OPERATOR)
		self.assertFalse(execution.results[0].deviation_record)

	def test_daily_check_summary_and_report(self):
		late = make_deviation(discovered_on=add_days(nowdate(), -60), raised_by=OPERATOR)
		created = check_deviations()
		self.assertTrue(
			frappe.db.exists("Agent Suggestion", {"rule_key": f"deviation:overdue:{late.name}"}), created
		)
		self.assertEqual(frappe.db.get_value("Deviation", late.name, "overdue"), 1)
		summary = get_deviation_summary()
		self.assertGreaterEqual(summary["overdue"], 1)
		columns, rows, *_ = review({"overdue_only": 1})
		self.assertIn(late.name, [r["name"] for r in rows])
		self.assertTrue(columns)
