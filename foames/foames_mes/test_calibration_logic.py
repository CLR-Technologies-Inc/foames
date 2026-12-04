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

"""Calibration rules and the equipment register rows, without a site."""

import unittest
from datetime import date

from foames.foames_mes import calibration as cal

TODAY = date(2026, 12, 3)


class TestPoints(unittest.TestCase):
	def test_absolute_tolerance(self):
		out = cal.judge_point({"nominal": 100, "as_found": "100.4"}, 0.5)
		self.assertEqual(out["as_found_result"], cal.PASS)
		self.assertEqual(out["as_left_result"], cal.PASS)  # not adjusted: as left is as found
		self.assertAlmostEqual(out["as_found_error"], 0.4)

	def test_percent_of_span_and_reading(self):
		self.assertAlmostEqual(cal.allowed_error(1, "Percent of Span", span=200), 2.0)
		self.assertAlmostEqual(cal.allowed_error(1, "Percent of Reading", nominal=-50), 0.5)
		with self.assertRaises(ValueError):
			cal.allowed_error(1, "Percent of Span")
		with self.assertRaises(ValueError):
			cal.allowed_error(-1, "Absolute")

	def test_adjusted_point(self):
		out = cal.judge_point({"nominal": 50, "as_found": 51, "as_left": 50.1}, 0.5)
		self.assertEqual(out["as_found_result"], cal.FAIL)
		self.assertEqual(out["as_left_result"], cal.PASS)

	def test_pending_and_missing_nominal(self):
		self.assertEqual(cal.judge_point({"nominal": 1, "as_found": ""}, 1)["as_found_result"], cal.PENDING)
		with self.assertRaises(ValueError):
			cal.judge_point({"as_found": 1}, 1)

	def test_record_result(self):
		p, f = cal.PASS, cal.FAIL
		self.assertEqual(cal.record_result([{"as_found_result": p, "as_left_result": p}]), cal.IN_TOLERANCE)
		self.assertEqual(cal.record_result([{"as_found_result": f, "as_left_result": p}]), cal.ADJUSTED)
		self.assertEqual(cal.record_result([{"as_found_result": f, "as_left_result": f}]), cal.FAILED)
		self.assertEqual(
			cal.record_result([{"as_found_result": cal.PENDING, "as_left_result": p}]), cal.INCOMPLETE
		)
		self.assertEqual(cal.record_result([]), cal.INCOMPLETE)
		self.assertTrue(cal.as_found_failed(cal.ADJUSTED))
		self.assertFalse(cal.as_found_failed(cal.IN_TOLERANCE))


class TestStatus(unittest.TestCase):
	def test_next_due(self):
		self.assertEqual(cal.next_due(date(2026, 1, 1), 365), date(2027, 1, 1))
		self.assertIsNone(cal.next_due(date(2026, 1, 1), 0))

	def test_status(self):
		base = {"last_calibrated_on": date(2026, 1, 1), "last_result": cal.IN_TOLERANCE}
		self.assertEqual(
			cal.instrument_status({**base, "next_due_on": date(2027, 1, 1)}, TODAY), cal.CALIBRATED
		)
		self.assertEqual(
			cal.instrument_status({**base, "next_due_on": date(2026, 12, 10)}, TODAY), cal.DUE_SOON
		)
		self.assertEqual(
			cal.instrument_status({**base, "next_due_on": date(2026, 12, 1)}, TODAY), cal.OVERDUE
		)
		self.assertEqual(cal.instrument_status({}, TODAY), cal.NOT_CALIBRATED)
		self.assertEqual(
			cal.instrument_status({**base, "last_result": cal.FAILED}, TODAY), cal.OUT_OF_TOLERANCE
		)
		self.assertEqual(cal.instrument_status({**base, "out_of_service": 1}, TODAY), cal.OUT_OF_SERVICE)

	def test_findings(self):
		instruments = [
			{"name": "TT-1", "critical": 1, "last_calibrated_on": "2025-01-01", "next_due_on": "2026-01-01"},
			{"name": "PG-2", "last_calibrated_on": "2026-01-01", "next_due_on": "2026-12-10"},
			{"name": "BAL-3", "critical": 1},
			{"name": "BAL-4"},
			{
				"name": "FT-5",
				"last_calibrated_on": "2026-11-01",
				"next_due_on": "2027-11-01",
				"open_assessment": "CAL-9",
			},
		]
		found = {f["rule_key"]: f for f in cal.findings(instruments, TODAY)}
		self.assertEqual(found["calibration:overdue:TT-1"]["severity"], "Critical")
		self.assertEqual(found["calibration:due:PG-2"]["severity"], "Info")
		self.assertIn("calibration:never:BAL-3", found)
		self.assertNotIn("calibration:never:BAL-4", found)
		self.assertEqual(found["calibration:impact:CAL-9"]["reference_doctype"], "Calibration Record")


class TestRegister(unittest.TestCase):
	def test_row_and_missing(self):
		row = cal.register_row("Machine", {"name": "FIL-1", "manufacturer": "Acme"})
		self.assertEqual(row["identifier"], "FIL-1")
		self.assertEqual(row["missing"], ["model", "serial number"])
		self.assertEqual(cal.register_row("Topology Asset", {"name": "host:gw"})["missing"], [])
		with self.assertRaises(ValueError):
			cal.register_row("Rack", {})


if __name__ == "__main__":
	unittest.main()
