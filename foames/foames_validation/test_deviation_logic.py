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

"""Deviation, concession and CAPA rules without a site."""

import unittest
from datetime import date

from foames.foames_validation import deviations as dv

TODAY = date(2026, 12, 3)


def deviation(**values):
	base = {
		"name": "DEV-1",
		"title": "Fill weight low",
		"classification": dv.MINOR,
		"category": "Process",
		"status": dv.OPEN,
		"description": "Three bottles under the lower limit",
		"impact_assessment": "Bottles were rejected at the checkweigher",
		"disposition": dv.ACCEPT,
		"raised_by": "op@example.com",
		"investigator": "eng@example.com",
		"discovered_on": date(2026, 11, 20),
		"machine": "FIL-1",
	}
	base.update(values)
	return base


def concession(**values):
	base = {
		"name": "CON-1",
		"title": "Alternate gasket",
		"approved": True,
		"withdrawn": False,
		"in_use": True,
		"scope": "Filler FIL-1, lots 100 to 120",
		"requirement": "Gasket part 123 rev C",
		"justification": "Same material and rating",
		"valid_from": date(2026, 12, 1),
		"valid_until": date(2026, 12, 31),
		"limit_quantity": True,
		"quantity_limit": 100,
		"quantity_used": 0,
	}
	base.update(values)
	return base


def capa(**values):
	base = {
		"name": "CAPA-1",
		"title": "Retrain on gasket change",
		"status": dv.CAPA_OPEN,
		"owner": "eng@example.com",
		"due_on": date(2026, 12, 20),
		"action_plan": "Retrain the shift",
	}
	base.update(values)
	return base


class TestDeviations(unittest.TestCase):
	def test_due_date_defaults_by_classification(self):
		self.assertEqual(dv.due_date(dv.CRITICAL, date(2026, 12, 1)), date(2026, 12, 16))
		self.assertEqual(dv.due_date(dv.MAJOR, "2026-12-01"), date(2026, 12, 31))
		self.assertEqual(dv.due_date(dv.MINOR, date(2026, 12, 1), "2026-12-05"), date(2026, 12, 5))
		self.assertIsNone(dv.due_date(dv.MINOR, None))

	def test_transitions(self):
		self.assertIsNone(dv.transition_problem(None, dv.OPEN))
		self.assertIsNone(dv.transition_problem(dv.OPEN, dv.INVESTIGATING))
		self.assertIsNone(dv.transition_problem(dv.PENDING_APPROVAL, dv.CLOSED))
		self.assertIsNotNone(dv.transition_problem(dv.OPEN, dv.CLOSED))
		self.assertIsNotNone(dv.transition_problem(dv.CLOSED, dv.OPEN))
		self.assertIsNotNone(dv.transition_problem(dv.CANCELLED, dv.OPEN))
		self.assertIsNotNone(dv.transition_problem(dv.OPEN, "Done"))

	def test_minor_closes_with_impact_and_disposition(self):
		self.assertEqual(dv.closure_problems(deviation(), "qa@example.com"), [])

	def test_closer_must_differ_from_raiser_and_investigator(self):
		for who in ("op@example.com", "eng@example.com"):
			problems = dv.closure_problems(deviation(), who)
			self.assertTrue(any("cannot also close" in p for p in problems), problems)

	def test_major_needs_root_cause_and_capa_or_reason(self):
		problems = dv.closure_problems(deviation(classification=dv.MAJOR), "qa@example.com")
		self.assertEqual(len(problems), 2, problems)
		ok = deviation(classification=dv.MAJOR, root_cause="Worn seal", capa="CAPA-1")
		self.assertEqual(dv.closure_problems(ok, "qa@example.com"), [])
		reason = deviation(classification=dv.CRITICAL, root_cause="Worn seal", no_capa_reason="One-off")
		self.assertEqual(dv.closure_problems(reason, "qa@example.com"), [])

	def test_conditions_needed_for_conditional_acceptance(self):
		problems = dv.closure_problems(deviation(disposition=dv.ACCEPT_CONDITIONS), "qa@example.com")
		self.assertEqual(len(problems), 1)
		self.assertEqual(
			dv.closure_problems(
				deviation(disposition=dv.ACCEPT_CONDITIONS, conditions="100% inspection"), "qa@example.com"
			),
			[],
		)

	def test_missing_fields_are_listed(self):
		problems = dv.closure_problems(
			deviation(description="", impact_assessment=" ", disposition=None), None
		)
		self.assertEqual(len(problems), 3, problems)

	def test_overdue_and_age(self):
		self.assertTrue(dv.is_overdue(deviation(discovered_on=date(2026, 10, 1)), TODAY))
		self.assertFalse(dv.is_overdue(deviation(discovered_on=date(2026, 10, 1), status=dv.CLOSED), TODAY))
		self.assertFalse(dv.is_overdue(deviation(), TODAY))
		self.assertEqual(dv.age_days(date(2026, 11, 20), TODAY), 13)
		self.assertEqual(dv.age_days(date(2026, 11, 20), TODAY, date(2026, 11, 25)), 5)
		self.assertEqual(dv.age_bucket(13), "8-30 days")
		self.assertEqual(dv.age_bucket(120), "Over 90 days")

	def test_recurrence_groups_subject_and_category(self):
		rows = [deviation(name=f"DEV-{i}", discovered_on=date(2026, 11, i + 1)) for i in range(3)]
		rows.append(deviation(name="DEV-9", category="Material"))
		rows.append(deviation(name="DEV-OLD", discovered_on=date(2026, 6, 1)))
		rows.append(deviation(name="DEV-X", status=dv.CANCELLED))
		found = dv.recurrences(rows, TODAY)
		self.assertEqual(len(found), 1)
		self.assertEqual(found[0]["subject"], "Machine FIL-1")
		self.assertEqual(found[0]["count"], 3)
		self.assertEqual(dv.recurrences(rows, TODAY, threshold=4), [])

	def test_subject_falls_back_to_process_then_source(self):
		self.assertEqual(dv.subject_of(deviation(machine=None, process_name="Fill")), "Process Fill")
		self.assertEqual(
			dv.subject_of(deviation(machine=None, source_doctype="SOP", source_name="S-1")), "SOP S-1"
		)
		self.assertIsNone(dv.subject_of(deviation(machine=None)))

	def test_summary(self):
		rows = [
			deviation(name="A"),
			deviation(name="B", classification=dv.CRITICAL, discovered_on=date(2026, 10, 1)),
			deviation(
				name="C", status=dv.CLOSED, discovered_on=date(2026, 11, 20), closed_on=date(2026, 11, 24)
			),
			deviation(
				name="D", status=dv.CLOSED, discovered_on=date(2026, 11, 1), closed_on=date(2026, 11, 11)
			),
			deviation(name="E", status=dv.CANCELLED),
		]
		s = dv.summary(rows, TODAY)
		self.assertEqual(s["open"], 2)
		self.assertEqual(s["overdue"], 1)
		self.assertEqual(s["by_classification"][dv.CRITICAL], 1)
		self.assertEqual(s["closed_last_30_days"], 2)
		self.assertEqual(s["median_days_to_close"], 7)

	def test_classification_for_result(self):
		self.assertEqual(dv.classification_for_result(True, None), dv.CRITICAL)
		self.assertEqual(dv.classification_for_result(False, "Rejected: the criterion is not met"), dv.MAJOR)
		self.assertEqual(
			dv.classification_for_result(False, "Accepted: no impact on the conclusion"), dv.MINOR
		)


class TestConcessions(unittest.TestCase):
	def test_status(self):
		self.assertEqual(dv.concession_status(concession(approved=False), TODAY), dv.DRAFT)
		self.assertEqual(dv.concession_status(concession(), TODAY), dv.ACTIVE)
		self.assertEqual(dv.concession_status(concession(withdrawn=True), TODAY), dv.WITHDRAWN)
		self.assertEqual(dv.concession_status(concession(valid_from=date(2026, 12, 10)), TODAY), dv.SCHEDULED)
		self.assertEqual(dv.concession_status(concession(), date(2027, 1, 1)), dv.EXPIRED)
		self.assertEqual(dv.concession_status(concession(quantity_used=100), TODAY), dv.EXHAUSTED)
		self.assertEqual(
			dv.concession_status(concession(limit_quantity=False, quantity_used=1000), TODAY), dv.ACTIVE
		)

	def test_definition_problems(self):
		self.assertEqual(dv.concession_problems(concession()), [])
		bad = concession(scope="", valid_until=date(2026, 11, 1), quantity_limit=0)
		self.assertEqual(len(dv.concession_problems(bad)), 3)

	def test_use_inside_and_outside_the_bounds(self):
		self.assertIsNone(dv.use_problem(concession(), 40, TODAY))
		self.assertIn("exceed", dv.use_problem(concession(quantity_used=80), 40, TODAY))
		self.assertIn("Expired", dv.use_problem(concession(), 1, date(2027, 1, 5)))
		self.assertIn("greater than zero", dv.use_problem(concession(), 0, TODAY))


class TestCAPA(unittest.TestCase):
	def test_status_follows_fields(self):
		self.assertEqual(dv.capa_status(capa()), dv.CAPA_OPEN)
		self.assertEqual(dv.capa_status(capa(action_taken="Started")), dv.CAPA_IN_PROGRESS)
		done = capa(action_taken="Retrained", implemented_on=date(2026, 12, 2))
		self.assertEqual(dv.capa_status(done), dv.CAPA_IMPLEMENTED)
		self.assertEqual(dv.capa_status({**done, "effectiveness_result": dv.EFFECTIVE}), dv.CAPA_CLOSED)
		self.assertEqual(
			dv.capa_status({**done, "effectiveness_result": dv.NOT_EFFECTIVE}), dv.CAPA_IN_PROGRESS
		)
		self.assertEqual(dv.capa_status(capa(status=dv.CAPA_CANCELLED)), dv.CAPA_CANCELLED)

	def test_effectiveness_rules(self):
		self.assertEqual(dv.capa_problems(capa()), [])
		self.assertEqual(len(dv.capa_problems(capa(implemented_on=date(2026, 12, 2)))), 1)
		own = capa(
			action_taken="Retrained",
			implemented_on=date(2026, 12, 2),
			effectiveness_result=dv.EFFECTIVE,
			effectiveness_evidence="No recurrence in 20 lots",
			effectiveness_checked_by="eng@example.com",
		)
		self.assertTrue(any("cannot check" in p for p in dv.capa_problems(own)))
		self.assertEqual(dv.capa_problems({**own, "effectiveness_checked_by": "qa@example.com"}), [])
		early = capa(
			effectiveness_result=dv.EFFECTIVE, effectiveness_evidence="x", effectiveness_checked_by="qa"
		)
		self.assertTrue(any("after the CAPA is implemented" in p for p in dv.capa_problems(early)))

	def test_effectiveness_due(self):
		self.assertEqual(dv.effectiveness_due(date(2026, 12, 1)), date(2027, 3, 1))
		self.assertEqual(dv.effectiveness_due(date(2026, 12, 1), due_on="2026-12-15"), date(2026, 12, 15))
		self.assertIsNone(dv.effectiveness_due(None))


class TestFindings(unittest.TestCase):
	def test_findings(self):
		devs = [
			deviation(name="LATE", classification=dv.CRITICAL, discovered_on=date(2026, 11, 1)),
			*[deviation(name=f"R{i}", discovered_on=date(2026, 11, 25)) for i in range(3)],
		]
		cons = [
			concession(name="ENDING", valid_until=date(2026, 12, 6)),
			concession(name="USED", quantity_used=100),
			concession(name="GONE", valid_until=date(2026, 11, 30)),
			concession(name="FINE"),
		]
		capas = [
			capa(name="LATE-CAPA", due_on=date(2026, 11, 30)),
			capa(name="CHECK", action_taken="x", implemented_on=date(2026, 8, 1)),
		]
		keys = {f["rule_key"]: f for f in dv.findings(devs, cons, capas, TODAY)}
		self.assertEqual(keys["deviation:overdue:LATE"]["severity"], "Critical")
		self.assertIn("deviation:recurring:Machine FIL-1:Process", keys)
		self.assertIn("concession:expiring:ENDING", keys)
		self.assertIn("concession:exhausted:USED", keys)
		self.assertIn("concession:expired:GONE", keys)
		self.assertNotIn("concession:expiring:FINE", keys)
		self.assertIn("capa:overdue:LATE-CAPA", keys)
		self.assertIn("capa:effectiveness:CHECK", keys)
		for f in keys.values():
			self.assertEqual(f["category"], "Quality")
			self.assertTrue(f["reference_name"])


if __name__ == "__main__":
	unittest.main()
