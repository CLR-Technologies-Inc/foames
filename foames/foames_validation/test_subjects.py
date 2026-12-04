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

"""Qualification of facility assets, topology assets and other systems on a Frappe site: subject
rules, the IQ-OQ sequence per subject, criteria judged from Building Point readings, the status
rows and the IQ templates."""

import frappe
from frappe.utils import add_to_date

from foames.foames_bms.test_bms_site import make_asset, make_point, make_zone
from foames.foames_validation import qualification as q
from foames.foames_validation.api import qualification_rows, subject_status
from foames.foames_validation.doctype.validation_protocol.validation_protocol import get_iq_template
from foames.foames_validation.test_validation import (
	MACHINE,
	OPERATOR,
	START,
	criterion,
	make_execution,
	make_protocol,
	normal,
	passing,
)
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import make_machine, make_user

ZONE = "T-VAL-SUBJ-ZONE"
ASSET = "T-VAL-AHU-1"
POINT = "T-VAL-AHU-1.SAT"


def facility_protocol(protocol_type="IQ", criteria=None, **overrides):
	values = {
		"subject_type": "Facility Asset",
		"facility_asset": ASSET,
		"machine": None,
		"title": f"{protocol_type} of {ASSET}",
		"criteria": criteria or [criterion("Installed per drawing")],
	}
	values.update(overrides)
	return make_protocol(protocol_type, **values)


class TestQualificationSubjects(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		make_user(OPERATOR, "FoaMES Operator")
		make_zone(ZONE)
		if not frappe.db.exists("Facility Asset", ASSET):
			make_asset(ASSET, system="Air Handling Unit", zone=ZONE)
		if not frappe.db.exists("Building Point", POINT):
			make_point(POINT, ASSET)

	def test_protocol_needs_its_subject(self):
		with self.assertRaises(frappe.ValidationError):
			facility_protocol(facility_asset=None)
		# A machine left on a facility protocol is cleared, since the asset is the subject.
		make_machine(MACHINE)
		protocol = facility_protocol(machine=MACHINE)
		self.assertEqual(protocol.subject, ASSET)
		self.assertFalse(protocol.machine)

	def test_other_system_and_sequence_per_subject(self):
		iq = make_protocol("IQ", subject_type="Other System", system_name="T-MES", machine=None)
		oq = make_protocol("OQ", subject_type="Other System", system_name="T-MES", machine=None)
		execution = make_execution(oq)
		execution.results[0].checked = "Yes"
		execution.save()
		with self.assertRaises(frappe.ValidationError):
			execution.submit()  # the IQ of T-MES is not current
		passing(make_execution(iq))
		self.assertEqual(subject_status("Other System", "T-MES", "IQ")["status"], q.QUALIFIED)
		execution.reload()
		execution.submit()
		self.assertEqual(execution.subject, "T-MES")
		rows = [r for r in qualification_rows() if r["subject"] == "T-MES"]
		self.assertEqual({r["protocol_type"] for r in rows}, {"IQ", "OQ"})
		self.assertTrue(all(r["subject_type"] == "Other System" for r in rows))

	def test_capability_from_building_point_readings(self):
		values = normal(30, 13.0, 0.2)
		for i, value in enumerate(values):
			frappe.get_doc(
				{
					"doctype": "Building Point Reading",
					"point": POINT,
					"timestamp": add_to_date(START, minutes=i + 1),
					"value": value,
					"quality": "Good",
					"reading_key": f"{POINT}@test-{i}",
				}
			).insert(ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "Building Point Reading",
				"point": POINT,
				"timestamp": add_to_date(START, minutes=40),
				"value": 99.0,
				"quality": "Bad",
				"reading_key": f"{POINT}@test-bad",
			}
		).insert(ignore_permissions=True)
		protocol = facility_protocol(
			"IQ",
			criteria=[
				criterion(
					"Supply air temperature capable",
					"Capability",
					source="Building Data",
					building_point=POINT,
					limits="Lower and Upper",
					lower_limit=11,
					upper_limit=15,
				)
			],
		)
		self.assertEqual(protocol.criteria[0].source, "Building Data")
		execution = make_execution(protocol)
		execution.evaluate_machine_data()
		row = execution.results[0]
		self.assertEqual(row.points, 30)  # the Bad reading is left out
		self.assertEqual(row.result, q.PASS)
		passing(execution)
		self.assertEqual(subject_status("Facility Asset", ASSET, "IQ")["status"], q.QUALIFIED)

	def test_building_data_needs_a_point(self):
		with self.assertRaises(frappe.ValidationError):
			facility_protocol(criteria=[criterion("Temp", "Statistical Control", source="Building Data")])

	def test_iq_template_rows_make_a_valid_protocol(self):
		rows = get_iq_template("HVAC")
		protocol = facility_protocol(criteria=rows, submit=False)
		self.assertEqual(len(protocol.criteria), len(rows))
