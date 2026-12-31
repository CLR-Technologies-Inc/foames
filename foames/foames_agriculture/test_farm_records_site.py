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

"""Conventional farm records on a site: crop input applications and the season's harvest hold, animal
treatments and withdrawal dates, agricultural water tests and the EUDR lot geolocation export."""

import json

import frappe
from frappe.utils import getdate

from foames.foames_agriculture import deforestation, eudr, safety
from foames.foames_agriculture.test_agriculture_site import make_season, make_zone, square
from foames.foames_agriculture.test_livestock_site import make_group, make_plan
from foames.tests_compat import IntegrationTestCase


def apply(season, **values):
	return frappe.get_doc(
		{
			"doctype": "Crop Input Application",
			"crop_season": season,
			"input_type": "Fungicide",
			"product_name": "T-Copper",
			"applied_at": "2026-03-01 08:00:00",
			**values,
		}
	).insert()


def treat(group, **values):
	return frappe.get_doc(
		{
			"doctype": "Livestock Treatment",
			"livestock_group": group,
			"product_name": "T-Oxytetracycline",
			"treated_on": "2026-03-01",
			**values,
		}
	).insert()


def country():
	if not frappe.db.exists("Country", "T-Testland"):
		frappe.get_doc({"doctype": "Country", "country_name": "T-Testland", "code": "tl"}).insert()
	return "T-Testland"


class TestCropInputApplication(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.plot = make_zone("T-REC Plot", boundary=square(0, 0))
		self.other = make_zone("T-REC Other Plot", boundary=square(1, 1))
		self.season = make_season(make_plan("T-REC Coffee").name, plots=[self.plot.name])

	def test_dates_plot_and_harvest_hold(self):
		first = apply(self.season.name, reentry_interval_hours=24, preharvest_interval_days=14)
		self.assertEqual(first.facility_zone, self.plot.name)
		self.assertEqual(str(first.reentry_from), "2026-03-02 08:00:00")
		self.assertEqual(getdate(first.harvest_from), getdate("2026-03-15"))
		later = apply(self.season.name, applied_at="2026-03-10 08:00:00", preharvest_interval_days=21)
		hold = frappe.db.get_value("Crop Season", self.season.name, "harvest_hold_until")
		self.assertEqual(getdate(hold), getdate("2026-03-31"))
		later.delete()
		hold = frappe.db.get_value("Crop Season", self.season.name, "harvest_hold_until")
		self.assertEqual(getdate(hold), getdate("2026-03-15"))

	def test_a_plot_outside_the_season_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			apply(self.season.name, facility_zone=self.other.name)


class TestLivestockTreatment(IntegrationTestCase):
	def test_withdrawal_dates_on_group_and_animals(self):
		group = make_group(
			"T-REC Dairy",
			animals=[{"tag_id": "T-REC-1"}, {"tag_id": "T-REC-2", "withdrawal_until": "2026-01-05"}],
		)
		treat(group.name, animal_tag="T-REC-1", milk_withdrawal_days=4, meat_withdrawal_days=28)
		herd = treat(group.name, milk_withdrawal_days=2)
		holds = frappe.db.get_value("Livestock Group", group.name, ["milk_hold_until", "meat_hold_until"])
		self.assertEqual([getdate(d) for d in holds], [getdate("2026-03-05"), getdate("2026-03-29")])
		group.reload()
		until = {a.tag_id: getdate(a.withdrawal_until) for a in group.animals}
		self.assertEqual(until, {"T-REC-1": getdate("2026-03-29"), "T-REC-2": getdate("2026-03-03")})
		herd.delete()
		group.reload()
		# T-REC-2 is no longer covered by any treatment, so it keeps the last date written.
		self.assertEqual(getdate(group.animals[1].withdrawal_until), getdate("2026-03-03"))
		self.assertEqual(
			getdate(frappe.db.get_value("Livestock Group", group.name, "milk_hold_until")),
			getdate("2026-03-05"),
		)

	def test_an_unknown_tag_is_refused(self):
		group = make_group("T-REC Beef", purpose="Meat", animals=[{"tag_id": "T-REC-9"}])
		with self.assertRaises(frappe.ValidationError):
			treat(group.name, animal_tag="T-REC-404")

	def test_a_national_id_listed_twice_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			make_group(
				"T-REC IDs",
				animals=[
					{"tag_id": "T-REC-A", "national_id": "N-1", "id_scheme": "T-Scheme"},
					{"tag_id": "T-REC-B", "national_id": "N-1", "id_scheme": "T-Scheme"},
				],
			)


class TestAgriculturalWaterTest(IntegrationTestCase):
	def test_results_and_source_type(self):
		well = make_zone("T-REC Well", zone_type="Water Source")
		test = frappe.get_doc(
			{
				"doctype": "Agricultural Water Test",
				"water_source": well.name,
				"water_use": safety.HARVEST,
				"sampled_on": "2026-03-01",
			}
		).insert()
		self.assertEqual(test.result, safety.AWAITING)
		test.update({"result_date": "2026-03-03", "e_coli_per_100ml": 2})
		test.save()
		self.assertEqual(test.result, safety.DO_NOT_USE)
		plot = make_zone("T-REC Not Water", boundary=square(0, 0))
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					"doctype": "Agricultural Water Test",
					"water_source": plot.name,
					"water_use": safety.GROWING,
					"sampled_on": "2026-03-01",
				}
			).insert()


class TestLotGeolocation(IntegrationTestCase):
	def test_coffee_season_export_and_readiness(self):
		plan = make_plan("T-REC EUDR Coffee")
		plan.eudr_commodity = "Coffee"
		plan.save()
		plot = make_zone("T-REC EUDR Plot", boundary=square(30, 0))
		season = make_season(plan.name, plots=[plot.name])
		self.assertEqual(season.eudr_commodity, "Coffee")
		out = deforestation.lot_geolocation("Crop Season", season.name)
		self.assertTrue(out["in_scope"])
		self.assertEqual(out["geojson"]["features"][0]["geometry"]["type"], "Polygon")
		self.assertEqual(len(out["needs"]), 4)
		season.update(
			{
				"eudr_country": country(),
				"eudr_producer": "T-REC Growers",
				"eudr_land_check": eudr.DEFORESTATION_FREE,
				"eudr_legality_check": eudr.LEGAL,
				"eudr_reference": "T-REC-DDS-1",
			}
		)
		season.save()
		out = deforestation.lot_geolocation("Crop Season", season.name)
		self.assertEqual(out["needs"], [])
		properties = out["geojson"]["features"][0]["properties"]
		self.assertEqual(properties["ProducerCountry"], "TL")
		self.assertEqual(properties["ProductionPlace"], plot.zone_name)
		json.dumps(out["geojson"])

	def test_cattle_group_exports_its_establishments(self):
		shed = make_zone(
			"T-REC EUDR Shed",
			zone_type="Animal Housing",
			boundary=json.dumps({"type": "Point", "coordinates": [30.5, 0.5]}),
		)
		group = make_group(
			"T-REC EUDR Herd",
			placements=[{"placement_type": "Housing", "facility_zone": shed.name, "from_date": "2026-01-01"}],
		)
		out = deforestation.lot_geolocation("Livestock Group", group.name)
		self.assertTrue(out["in_scope"])
		self.assertEqual(
			out["geojson"]["features"][0]["geometry"], {"type": "Point", "coordinates": [30.5, 0.5]}
		)
		goats = make_group("T-REC EUDR Goats", species="Goat")
		self.assertFalse(deforestation.lot_geolocation("Livestock Group", goats.name)["in_scope"])

	def test_other_doctypes_are_refused(self):
		with self.assertRaises(frappe.ValidationError):
			deforestation.lot_geolocation("Facility Zone", "T-REC None")
