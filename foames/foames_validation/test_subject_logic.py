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

"""Qualification subjects other than machines, and the infrastructure IQ templates, without a site."""

import unittest

from foames.foames_validation import qualification as q
from foames.foames_validation import templates


class TestSubjects(unittest.TestCase):
	def test_legacy_record_is_about_its_machine(self):
		self.assertEqual(q.subject_of({"protocol_type": "IQ", "machine": "FIL-1"}), ("Machine", "FIL-1"))

	def test_each_subject_type(self):
		self.assertEqual(
			q.subject_of(
				{"protocol_type": "IQ", "subject_type": "Facility Asset", "facility_asset": "AHU-1"}
			),
			("Facility Asset", "AHU-1"),
		)
		self.assertEqual(
			q.subject_of(
				{"protocol_type": "OQ", "subject_type": "Topology Asset", "topology_asset": "host:gw1"}
			),
			("Topology Asset", "host:gw1"),
		)
		self.assertEqual(
			q.subject_of({"protocol_type": "PQ", "subject_type": "Other System", "system_name": " MES "}),
			("Other System", "MES"),
		)
		# process types ignore the subject type
		self.assertEqual(
			q.subject_of({"protocol_type": "PPQ", "subject_type": "Facility Asset", "process_name": "Fill"}),
			("Process", "Fill"),
		)

	def test_subject_problem(self):
		self.assertIsNone(q.subject_problem({"protocol_type": "IQ", "machine": "FIL-1"}))
		self.assertIn(
			"set the Facility Asset",
			q.subject_problem({"protocol_type": "IQ", "subject_type": "Facility Asset"}),
		)
		self.assertIn(
			"System Name", q.subject_problem({"protocol_type": "OQ", "subject_type": "Other System"})
		)
		self.assertIn("set the Process", q.subject_problem({"protocol_type": "CPV"}))
		self.assertIn(
			"unknown subject type", q.subject_problem({"protocol_type": "IQ", "subject_type": "Rack"})
		)

	def test_findings_name_the_subject(self):
		rows = [
			{
				"subject_type": "Facility Asset",
				"subject": "CH-1",
				"protocol_type": "IQ",
				"protocol": "VP-1",
				"status": q.EXPIRED,
				"qualified_until": "2026-11-01",
				"days_left": -5,
				"execution": "VE-1",
			}
		]
		finding = q.findings(rows)[0]
		self.assertEqual(finding["rule_key"], "validation:Facility Asset:CH-1:IQ")
		self.assertIn("facility asset CH-1", finding["title"])
		self.assertIn("equipment", finding["suggestion"])


class TestTemplates(unittest.TestCase):
	def test_every_template_row_is_a_valid_criterion(self):
		self.assertEqual(len(templates.template_names()), 6)
		for name in templates.template_names():
			rows = templates.template_rows(name)
			self.assertTrue(rows, name)
			for row in rows:
				self.assertIn(row["check_type"], q.CHECK_TYPES)
				self.assertTrue(row["criterion"] and row["method"])
				if row["check_type"] == "Numeric Range":
					lower = row.get("lower_limit") if row["limits"] != "Upper Only" else None
					upper = row.get("upper_limit") if row["limits"] != "Lower Only" else None
					self.assertTrue(lower is not None or upper is not None, row)
					# the criterion can be judged by the qualification rules
					q.evaluate(
						{"check_type": "Numeric Range", "lower_limit": lower, "upper_limit": upper},
						{"value": 1},
					)

	def test_rows_are_copies(self):
		rows = templates.template_rows("HVAC")
		rows[0]["criterion"] = "changed"
		self.assertNotEqual(templates.template_rows("HVAC")[0]["criterion"], "changed")

	def test_unknown_template(self):
		with self.assertRaises(ValueError):
			templates.template_rows("Nope")


if __name__ == "__main__":
	unittest.main()
