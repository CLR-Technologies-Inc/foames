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

"""Calibration and the equipment register on a Frappe site."""

import frappe
from frappe.utils import add_days, nowdate

from foames.foames_mes import calibration as cal
from foames.foames_mes.report.equipment_register.equipment_register import execute as register
from foames.foames_mes.tasks import check_calibrations
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import make_machine

INSTRUMENT = "T-CAL-TT-101"


def make_instrument(name=INSTRUMENT, **values):
	if frappe.db.exists("Measuring Instrument", name):
		frappe.delete_doc("Measuring Instrument", name, force=True)
	doc = {
		"doctype": "Measuring Instrument",
		"instrument_id": name,
		"title": "Seal bar thermometer",
		"critical": 1,
		"range_low": 0,
		"range_high": 200,
		"unit": "degC",
		"tolerance": 0.5,
		"tolerance_type": "Absolute",
		"calibration_interval_days": 180,
	}
	doc.update(values)
	return frappe.get_doc(doc).insert()


def calibrate(points, calibrated_on=None, submit=True):
	doc = frappe.get_doc(
		{
			"doctype": "Calibration Record",
			"instrument": INSTRUMENT,
			"calibrated_on": calibrated_on or nowdate(),
			"performed_by": "Metrology lab",
			"reference_standard": "PRT S/N 1234, cert 2026-55",
			"points": points,
		}
	).insert()
	if submit:
		doc.submit()
	return doc


class TestCalibration(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		make_instrument()

	def test_in_tolerance_updates_instrument(self):
		record = calibrate([{"nominal": 100, "as_found": "100.2"}, {"nominal": 150, "as_found": "149.7"}])
		self.assertEqual(record.result, cal.IN_TOLERANCE)
		instrument = frappe.get_doc("Measuring Instrument", INSTRUMENT)
		self.assertEqual(instrument.last_record, record.name)
		self.assertEqual(str(instrument.next_due_on), str(add_days(nowdate(), 180)))
		self.assertEqual(instrument.status, cal.CALIBRATED)

	def test_adjusted_needs_impact_assessment(self):
		record = calibrate([{"nominal": 100, "as_found": "101", "as_left": "100.1"}])
		self.assertEqual(record.result, cal.ADJUSTED)
		self.assertTrue(record.needs_impact_assessment())
		check_calibrations()
		self.assertTrue(
			frappe.db.exists("Agent Suggestion", {"rule_key": f"calibration:impact:{record.name}"})
		)
		record.impact_assessment = "Lots 41-44 re-checked; no effect"
		record.save()
		self.assertEqual(
			frappe.db.get_value("Calibration Record", record.name, "impact_assessed_by"), "Administrator"
		)

	def test_failed_as_left_is_out_of_tolerance(self):
		calibrate([{"nominal": 100, "as_found": "103"}])
		self.assertEqual(
			frappe.db.get_value("Measuring Instrument", INSTRUMENT, "status"), cal.OUT_OF_TOLERANCE
		)

	def test_incomplete_cannot_be_submitted(self):
		record = calibrate([{"nominal": 100}], submit=False)
		self.assertEqual(record.result, cal.INCOMPLETE)
		with self.assertRaises(frappe.ValidationError):
			record.submit()

	def test_overdue_suggestion(self):
		calibrate([{"nominal": 100, "as_found": "100"}], calibrated_on=add_days(nowdate(), -200))
		check_calibrations()
		self.assertEqual(frappe.db.get_value("Measuring Instrument", INSTRUMENT, "status"), cal.OVERDUE)
		self.assertTrue(
			frappe.db.exists("Agent Suggestion", {"rule_key": f"calibration:overdue:{INSTRUMENT}"})
		)

	def test_register_lists_machines_and_instruments(self):
		make_machine("T-REG-1")
		frappe.db.set_value("Machine", "T-REG-1", {"manufacturer": "Acme", "model_number": "F-200"})
		_columns, rows = register({})
		by_name = {(r["kind"], r["name"]): r for r in rows}
		self.assertEqual(by_name[("Machine", "T-REG-1")]["missing"], "serial number")
		self.assertIn(("Measuring Instrument", INSTRUMENT), by_name)
		_columns, incomplete = register({"incomplete_only": 1, "kind": "Machine"})
		self.assertTrue(all(r["kind"] == "Machine" and r["missing"] for r in incomplete))
