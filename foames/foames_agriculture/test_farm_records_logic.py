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

"""Conventional farm record pure logic: EUDR plot geolocation and lot readiness, crop input holds,
animal withdrawal dates and agricultural water results. No site needed."""

import json
import unittest
from datetime import date, datetime

from foames.foames_agriculture import eudr, livestock, safety

# About 0.11 km a side at the equator: 1.24 ha.
SMALL = [[30.0, 0.0], [30.001, 0.0], [30.001, 0.001], [30.0, 0.001], [30.0, 0.0]]
# About 0.33 km a side: 11 ha.
LARGE = [[30.0, 0.0], [30.003, 0.0], [30.003, 0.003], [30.0, 0.003], [30.0, 0.0]]


def polygon(*rings):
	return json.dumps({"type": "Polygon", "coordinates": list(rings)})


def point(lon, lat, **properties):
	return json.dumps(
		{
			"type": "Feature",
			"properties": properties,
			"geometry": {"type": "Point", "coordinates": [lon, lat]},
		}
	)


class TestPlotGeometry(unittest.TestCase):
	def test_polygon_closes_and_rounds_to_six_decimals(self):
		ring = [[30.12345678, 0.1], [30.2, 0.1], [30.2, 0.2], [30.12345678, 0.1]]
		geometry, _area, errors = eudr.plot_geometry(polygon(ring), 3.0)
		self.assertEqual(errors, [])
		self.assertEqual(geometry["type"], "Polygon")
		outer = geometry["coordinates"][0]
		self.assertEqual(outer[0], [30.123457, 0.1])
		self.assertEqual(outer[0], outer[-1])

	def test_several_polygons_export_as_a_multipolygon(self):
		boundary = json.dumps(
			{
				"type": "FeatureCollection",
				"features": [
					{
						"type": "Feature",
						"properties": {},
						"geometry": {"type": "Polygon", "coordinates": [SMALL]},
					},
					{
						"type": "Feature",
						"properties": {},
						"geometry": {"type": "Polygon", "coordinates": [LARGE]},
					},
				],
			}
		)
		geometry, _area, errors = eudr.plot_geometry(boundary, 12)
		self.assertEqual(errors, [])
		self.assertEqual(geometry["type"], "MultiPolygon")
		self.assertEqual(len(geometry["coordinates"]), 2)

	def test_a_hole_is_refused(self):
		hole = [[30.0001, 0.0001], [30.0002, 0.0001], [30.0002, 0.0002], [30.0001, 0.0001]]
		geometry, _area, errors = eudr.plot_geometry(polygon(LARGE, hole), 11)
		self.assertIsNone(geometry)
		self.assertIn("hole", errors[0])

	def test_a_point_carries_its_area_up_to_four_hectares(self):
		geometry, area, errors = eudr.plot_geometry(point(30.5, 0.5), 2.5)
		self.assertEqual(errors, [])
		self.assertEqual(geometry, {"type": "Point", "coordinates": [30.5, 0.5]})
		self.assertEqual(area, 2.5)

	def test_a_point_over_four_hectares_needs_a_polygon_except_for_cattle(self):
		_geometry, _area, errors = eudr.plot_geometry(point(30.5, 0.5), 6)
		self.assertIn("need a polygon", errors[0])
		geometry, _area, errors = eudr.plot_geometry(point(30.5, 0.5), 6, cattle=True)
		self.assertEqual(errors, [])
		self.assertEqual(geometry["type"], "Point")

	def test_a_circle_exports_as_its_centre_with_its_area(self):
		circle = point(30.5, 0.5, point_type="circle", radius=50)
		geometry, area, errors = eudr.plot_geometry(circle)
		self.assertEqual(errors, [])
		self.assertEqual(geometry["coordinates"], [30.5, 0.5])
		self.assertAlmostEqual(area, 0.7854, places=3)

	def test_no_geometry_and_bad_geometry(self):
		self.assertEqual(eudr.plot_geometry(None)[2], ["has no boundary or point"])
		self.assertTrue(eudr.plot_geometry("{not json")[2])


class TestLotGeolocation(unittest.TestCase):
	def test_feature_properties(self):
		plots = [
			{"name": "Z-1", "title": "Upper block", "boundary": polygon(SMALL), "area_ha": 1.24},
			{"name": "Z-2", "boundary": point(30.5, 0.5), "area_ha": 2},
			{"name": "Z-3", "boundary": None},
		]
		geojson, errors = eudr.lot_geolocation(plots, "Sample Growers", "ug")
		self.assertEqual(geojson["type"], "FeatureCollection")
		features = geojson["features"]
		self.assertEqual(len(features), 2)
		first, second = features[0], features[1]
		self.assertEqual(
			first["properties"],
			{"ProductionPlace": "Upper block", "ProducerName": "Sample Growers", "ProducerCountry": "UG"},
		)
		self.assertEqual(second["properties"]["Area"], 2.0)
		self.assertEqual(errors, ["Plot Z-3 has no boundary or point"])


class TestReadiness(unittest.TestCase):
	def test_a_complete_lot_is_ready(self):
		lot = {
			"eudr_country": "Uganda",
			"eudr_land_check": eudr.DEFORESTATION_FREE,
			"eudr_legality_check": eudr.LEGAL,
			"eudr_reference": "26UGXXXXXX",
		}
		self.assertEqual(eudr.readiness(lot, 1), [])

	def test_an_empty_lot_lists_every_need(self):
		needs = eudr.readiness({}, 0, ["Plot Z-3 has no boundary or point"])
		self.assertEqual(len(needs), 6)
		self.assertIn("Plot Z-3 has no boundary or point", needs)

	def test_failed_checks_are_named(self):
		lot = {"eudr_land_check": eudr.DEFORESTED, "eudr_legality_check": eudr.NOT_LEGAL}
		needs = " ".join(eudr.readiness(lot, 1))
		self.assertIn("keeps the lot off the EU market", needs)
		self.assertIn("breaks the laws", needs)


class TestCropInputs(unittest.TestCase):
	def test_reentry_and_harvest_dates(self):
		applied = datetime(2026, 3, 1, 8, 0)
		self.assertEqual(safety.reentry_from(applied, 12), datetime(2026, 3, 1, 20, 0))
		self.assertEqual(safety.reentry_from("2026-03-01 08:00:00", 0), None)
		self.assertEqual(safety.after_days(applied, 14), date(2026, 3, 15))
		self.assertEqual(safety.after_days("2026-03-01", 0), None)

	def test_latest_date(self):
		self.assertEqual(safety.latest([None, "2026-03-15", date(2026, 4, 1), ""]), date(2026, 4, 1))
		self.assertIsNone(safety.latest([None, ""]))

	def test_application_errors(self):
		errors = safety.application_errors({"rate": -1, "facility_zone": "P-9"}, ["P-1"])
		self.assertEqual(errors, ["The rate cannot be negative", "Plot P-9 is not one of the season's plots"])
		self.assertEqual(safety.application_errors({"facility_zone": "P-1"}, ["P-1"]), [])


class TestTreatments(unittest.TestCase):
	def test_treatment_errors(self):
		self.assertEqual(
			safety.treatment_errors({"animal_tag": "UG-9", "milk_withdrawal_days": -2}, ["UG-1"]),
			["The milk withdrawal period cannot be negative", "Animal UG-9 is not in the group"],
		)
		self.assertEqual(safety.treatment_errors({"animal_tag": "ug-1"}, ["UG-1"]), [])

	def test_withdrawal_covers_tag_and_whole_group_treatments(self):
		treatments = [
			{"animal_tag": "UG-1", "milk_until": date(2026, 3, 5), "meat_until": date(2026, 3, 20)},
			{"animal_tag": "", "milk_until": date(2026, 3, 9), "meat_until": None},
			{"animal_tag": "UG-2", "milk_until": date(2026, 4, 1), "meat_until": None},
		]
		covering = safety.treatments_for("ug-1", treatments)
		self.assertEqual(len(covering), 2)
		self.assertEqual(safety.withdrawal_until(covering), date(2026, 3, 20))


class TestWater(unittest.TestCase):
	def test_results(self):
		self.assertEqual(safety.water_result(safety.HARVEST, 0, None), safety.AWAITING)
		self.assertEqual(safety.water_result(safety.HARVEST, 1, "2026-03-02"), safety.DO_NOT_USE)
		self.assertEqual(safety.water_result(safety.HARVEST, 0, "2026-03-02"), safety.NONE_DETECTED)
		self.assertEqual(safety.water_result(safety.GROWING, 40, "2026-03-02"), safety.RECORDED)

	def test_errors(self):
		self.assertEqual(
			safety.water_errors(
				{"e_coli_per_100ml": -1, "sampled_on": "2026-03-02", "result_date": "2026-03-01"}
			),
			["The E. coli count cannot be negative", "The result date falls before the sampling date"],
		)


class TestNationalId(unittest.TestCase):
	def test_a_national_id_listed_twice_in_one_scheme(self):
		animals = [
			{"tag_id": "A", "national_id": "UG-0001", "id_scheme": "NAITS"},
			{"tag_id": "B", "national_id": "ug-0001", "id_scheme": "naits"},
			{"tag_id": "C", "national_id": "UG-0001", "id_scheme": "Other"},
		]
		self.assertEqual(livestock.animal_errors(animals), ["Animal B: national ID ug-0001 is listed twice"])


if __name__ == "__main__":
	unittest.main()
