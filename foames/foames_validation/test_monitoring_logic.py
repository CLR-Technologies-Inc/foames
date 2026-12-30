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

"""Monitoring period sampling bases and evaluation, without a site."""

import random
import unittest
from datetime import date

from foames.foames_validation import monitoring as mon

TODAY = date(2026, 12, 3)
WINDOW = {"start": date(2026, 11, 1), "end": date(2026, 12, 31)}


class TestBases(unittest.TestCase):
	def test_iso_2859_code_letters(self):
		self.assertEqual(mon.code_letter(1000, "II"), "J")
		self.assertEqual(mon.code_letter(8, "II"), "A")
		self.assertEqual(mon.code_letter(9, "II"), "B")
		self.assertEqual(mon.code_letter(500001, "III"), "R")
		self.assertEqual(mon.code_letter(3000, "S-2"), "D")
		self.assertEqual(mon.iso_2859_sample_size(1000), 80)
		self.assertEqual(mon.iso_2859_sample_size(200000), 800)
		self.assertEqual(mon.iso_2859_sample_size(600000), 1250)
		self.assertEqual(mon.iso_2859_sample_size(3, "III"), 3)  # never more than the lot
		with self.assertRaises(ValueError):
			mon.code_letter(1)
		with self.assertRaises(ValueError):
			mon.code_letter(100, "IV")

	def test_success_run(self):
		self.assertEqual(mon.success_run_sample_size(0.95, 0.95), 59)
		self.assertEqual(mon.success_run_sample_size(0.99, 0.95), 299)
		self.assertEqual(mon.success_run_sample_size(0.90, 0.90), 22)
		with self.assertRaises(ValueError):
			mon.success_run_sample_size(1, 0.95)

	def test_targets(self):
		self.assertEqual(mon.sample_target({"basis": mon.FIXED, "fixed_count": 30}), 30)
		self.assertEqual(mon.sample_target({"basis": mon.ISO_2859, "lot_size": 1000}), 80)
		self.assertEqual(
			mon.sample_target({"basis": mon.SUCCESS_RUN, "reliability": 0.95, "confidence": 0.95}), 59
		)
		self.assertIsNone(mon.sample_target({"basis": mon.DURATION}))
		with self.assertRaises(ValueError):
			mon.sample_target({"basis": mon.FIXED})
		with self.assertRaises(ValueError):
			mon.sample_target({"basis": "Ten percent"})
		self.assertEqual(mon.acceptance_number({"basis": mon.SUCCESS_RUN, "acceptance_number": 3}), 0)
		self.assertEqual(mon.acceptance_number({"basis": mon.FIXED, "acceptance_number": 2}), 2)


class TestEvaluate(unittest.TestCase):
	@staticmethod
	def plan(**values):
		return {"basis": mon.FIXED, "fixed_count": 50, **WINDOW, **values}

	def test_statuses(self):
		self.assertEqual(mon.evaluate(self.plan(), 0, 0, date(2026, 10, 1))["status"], mon.PLANNED)
		running = mon.evaluate(self.plan(), 20, 0, TODAY)
		self.assertEqual(running["status"], mon.IN_PROGRESS)
		self.assertAlmostEqual(running["progress"], 0.4)
		self.assertEqual(mon.evaluate(self.plan(), 50, 0, TODAY)["status"], mon.TARGET_MET)
		self.assertEqual(mon.evaluate(self.plan(), 50, 1, TODAY)["status"], mon.FAILED)
		self.assertEqual(mon.evaluate(self.plan(acceptance_number=1), 50, 1, TODAY)["status"], mon.TARGET_MET)
		self.assertEqual(mon.evaluate(self.plan(), 20, 0, date(2027, 1, 2))["status"], mon.ENDED_SHORT)

	def test_duration(self):
		plan = {"basis": mon.DURATION, **WINDOW}
		self.assertEqual(mon.evaluate(plan, 5, 0, TODAY)["status"], mon.IN_PROGRESS)
		self.assertEqual(mon.evaluate(plan, 5, 0, date(2027, 1, 2))["status"], mon.TARGET_MET)

	def test_capability(self):
		rng = random.Random(3)
		good = [rng.gauss(10, 0.05) for _ in range(60)]
		plan = self.plan(lower_limit=9.5, upper_limit=10.5, min_ppk=1.33)
		self.assertEqual(mon.evaluate(plan, 60, 0, TODAY, good)["status"], mon.TARGET_MET)
		wide = [rng.gauss(10, 0.3) for _ in range(60)]
		result = mon.evaluate(plan, 60, 0, TODAY, wide)
		self.assertEqual(result["status"], mon.IN_PROGRESS)  # target reached, capability not yet
		self.assertEqual(mon.evaluate(plan, 60, 0, date(2027, 1, 2), wide)["status"], mon.FAILED)
		self.assertTrue(result["problems"])
		self.assertEqual(mon.evaluate(plan, 1, 0, TODAY, [10.0])["status"], mon.IN_PROGRESS)

	def test_findings(self):
		periods = [
			{"name": "MP-1", "status": mon.FAILED},
			{"name": "MP-2", "status": mon.ENDED_SHORT, "sampled": 3, "target": 50},
			{"name": "MP-3", "status": mon.TARGET_MET},
			{"name": "MP-4", "status": mon.IN_PROGRESS},
		]
		found = {f["rule_key"]: f["severity"] for f in mon.findings(periods)}
		self.assertEqual(
			found,
			{
				"monitoring:failed:MP-1": "Critical",
				"monitoring:ended-short:MP-2": "Warning",
				"monitoring:target-met:MP-3": "Info",
			},
		)


if __name__ == "__main__":
	unittest.main()
