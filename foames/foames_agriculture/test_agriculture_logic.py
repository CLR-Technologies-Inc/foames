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

"""Agriculture pure logic: plot boundaries, areas and point location, the season schedule, task
status from runs and the findings. No site needed."""

import json
import math
import unittest
from datetime import date

from foames.foames_agriculture import crops, geo

# About 111.2 m per 0.001 degree of latitude on the mean sphere.
DEG = math.radians(1) * geo.EARTH_RADIUS_M


def square(lon, lat, side_deg, hole=None):
	ring = [
		[lon, lat],
		[lon + side_deg, lat],
		[lon + side_deg, lat + side_deg],
		[lon, lat + side_deg],
		[lon, lat],
	]
	rings = [ring]
	if hole:
		rings.append(hole)
	return {"type": "Polygon", "coordinates": rings}


def collection(*geometries, properties=None):
	return {
		"type": "FeatureCollection",
		"features": [{"type": "Feature", "properties": properties or {}, "geometry": g} for g in geometries],
	}


class TestBoundaryArea(unittest.TestCase):
	def test_small_square_at_the_equator(self):
		expected = (0.001 * DEG) ** 2
		self.assertAlmostEqual(geo.area_m2(square(0, 0, 0.001)), expected, delta=expected * 1e-4)

	def test_area_shrinks_with_latitude(self):
		at_60 = geo.area_m2(square(10, 60, 0.001))
		self.assertAlmostEqual(
			at_60 / geo.area_m2(square(10, 0, 0.001)), math.cos(math.radians(60)), places=3
		)

	def test_orientation_and_closing_point_do_not_matter(self):
		ring = [[0, 0], [0, 0.001], [0.001, 0.001], [0.001, 0]]
		self.assertAlmostEqual(
			geo.area_m2({"type": "Polygon", "coordinates": [ring]}),
			geo.area_m2(square(0, 0, 0.001)),
			places=3,
		)

	def test_holes_are_subtracted(self):
		hole = [[0.0004, 0.0004], [0.0006, 0.0004], [0.0006, 0.0006], [0.0004, 0.0006], [0.0004, 0.0004]]
		full, holed = geo.area_m2(square(0, 0, 0.001)), geo.area_m2(square(0, 0, 0.001, hole))
		self.assertAlmostEqual(holed, full * (1 - 0.04), delta=full * 1e-3)

	def test_feature_collection_json_string_multipolygon_and_circle(self):
		multi = {
			"type": "MultiPolygon",
			"coordinates": [square(0, 0, 0.001)["coordinates"], square(1, 0, 0.001)["coordinates"]],
		}
		circle = {"type": "Point", "coordinates": [2, 0]}
		boundary = {
			"type": "FeatureCollection",
			"features": [
				{"type": "Feature", "properties": {}, "geometry": multi},
				{"type": "Feature", "properties": {"point_type": "circle", "radius": 50}, "geometry": circle},
				{"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [3, 0]}},
			],
		}
		expected = 2 * geo.area_m2(square(0, 0, 0.001)) + math.pi * 50 * 50
		self.assertAlmostEqual(geo.area_m2(json.dumps(boundary)), expected, places=2)

	def test_hectares(self):
		# A 100 m x 100 m plot near the equator is about one hectare.
		side = 100 / DEG
		self.assertAlmostEqual(geo.area_hectares(square(0, 0, side)), 1.0, places=3)

	def test_empty_boundary_has_no_area(self):
		for empty in (None, "", {}, collection()):
			self.assertEqual(geo.area_m2(empty), 0.0)

	def test_antimeridian_edge_takes_the_short_way(self):
		across = {
			"type": "Polygon",
			"coordinates": [[[179.9995, 0], [-179.9995, 0], [-179.9995, 0.001], [179.9995, 0.001]]],
		}
		self.assertAlmostEqual(geo.area_m2(across), geo.area_m2(square(0, 0, 0.001)), delta=1.0)
		self.assertTrue(geo.contains(across, 179.99975, 0.0005))
		self.assertTrue(geo.contains(across, -179.99975, 0.0005))
		self.assertFalse(geo.contains(across, 0, 0.0005))

	def test_bad_boundaries_are_refused(self):
		bad = (
			"{not json",
			[1, 2],
			{"type": "Polygon", "coordinates": [[[0, 0], [1, 1], [0, 0]]]},
			{"type": "Polygon", "coordinates": [[[0, 0], [200, 0], [0, 1]]]},
			{"type": "Polygon", "coordinates": [[[0, 0], ["a", 0], [0, 1]]]},
			{"type": "Polygon", "coordinates": []},
			collection(
				{"type": "Point", "coordinates": [0, 0]}, properties={"point_type": "circle", "radius": -1}
			),
		)
		for boundary in bad:
			with self.subTest(boundary=boundary), self.assertRaises(geo.BoundaryError):
				geo.area_m2(boundary)


class TestLocate(unittest.TestCase):
	def test_contains_respects_holes(self):
		hole = [[0.0004, 0.0004], [0.0006, 0.0004], [0.0006, 0.0006], [0.0004, 0.0006]]
		plot = square(0, 0, 0.001, hole)
		self.assertTrue(geo.contains(plot, 0.0002, 0.0002))
		self.assertFalse(geo.contains(plot, 0.0005, 0.0005))
		self.assertFalse(geo.contains(plot, 0.002, 0.0005))

	def test_circle(self):
		circle = collection(
			{"type": "Point", "coordinates": [0, 0]}, properties={"point_type": "circle", "radius": 100}
		)
		self.assertTrue(geo.contains(circle, 0, 50 / DEG))
		self.assertFalse(geo.contains(circle, 0, 150 / DEG))

	def test_most_specific_zone_first(self):
		zones = [
			{"name": "Field A", "boundary": square(0, 0, 0.01)},
			{"name": "Plot A1", "boundary": square(0, 0, 0.001)},
			{"name": "Field B", "boundary": square(1, 1, 0.01)},
			{"name": "Broken", "boundary": "{not json"},
			{"name": "No boundary", "boundary": None},
		]
		found = geo.locate(zones, 0.0005, 0.0005)
		self.assertEqual([z["name"] for z in found], ["Plot A1", "Field A"])
		self.assertEqual(geo.locate(zones, 5, 5), [])

	def test_equal_rounded_areas_sort_by_exact_area(self):
		# About 10.00 m and 10.01 m squares: both round to 0.0100 ha.
		zones = [
			{"name": "A field", "boundary": square(0, 0, 0.0000900)},
			{"name": "Z plot", "boundary": square(0, 0, 0.0000899)},
		]
		found = geo.locate(zones, 0.00001, 0.00001)
		self.assertEqual([z["area_ha"] for z in found], [0.01, 0.01])
		self.assertEqual([z["name"] for z in found], ["Z plot", "A field"])

	def test_point_out_of_range_is_refused(self):
		with self.assertRaises(geo.BoundaryError):
			geo.contains(square(0, 0, 1), 0, 95)


class TestSchedule(unittest.TestCase):
	START = date(2026, 3, 1)

	def test_days_count_from_one(self):
		self.assertEqual(crops.day_date(self.START, 1), self.START)
		self.assertEqual(crops.day_date(self.START, 10), date(2026, 3, 10))
		self.assertEqual(crops.season_end(self.START, 120), date(2026, 6, 28))
		with self.assertRaises(ValueError):
			crops.season_end(self.START, 0)

	def test_schedule_rows(self):
		rows = crops.schedule(
			self.START,
			[
				{"task_name": " Plant ", "work_instruction": "WI-PLANT", "start_day": 1, "end_day": 2},
				{"task_name": "Scout", "start_day": 30, "end_day": 30},
			],
		)
		self.assertEqual(
			rows,
			[
				{
					"task_name": "Plant",
					"work_instruction": "WI-PLANT",
					"planned_start": date(2026, 3, 1),
					"planned_end": date(2026, 3, 2),
				},
				{
					"task_name": "Scout",
					"work_instruction": None,
					"planned_start": date(2026, 3, 30),
					"planned_end": date(2026, 3, 30),
				},
			],
		)

	def test_plan_errors(self):
		self.assertEqual(crops.plan_errors([{"task_name": "Plant", "start_day": 1, "end_day": 3}], 90), [])
		errors = crops.plan_errors(
			[
				{"task_name": "Early", "start_day": 0, "end_day": 1},
				{"task_name": "Backwards", "start_day": 5, "end_day": 4},
				{"task_name": "", "start_day": 80, "end_day": 95},
			],
			90,
		)
		self.assertEqual(len(errors), 3)
		self.assertIn("row 3", errors[2])
		self.assertTrue(crops.plan_errors([], 0))


class TestStatus(unittest.TestCase):
	def test_task_status_from_run(self):
		self.assertEqual(crops.task_status(None), crops.PENDING)
		self.assertEqual(crops.task_status("In Progress"), crops.IN_PROGRESS)
		self.assertEqual(crops.task_status("On Hold"), crops.IN_PROGRESS)
		self.assertEqual(crops.task_status("Completed"), crops.DONE)
		self.assertEqual(crops.task_status("Aborted"), crops.STOPPED)

	def test_season_becomes_active_on_its_first_started_task(self):
		self.assertEqual(crops.season_status("Planned", ["Pending", "Pending"]), "Planned")
		self.assertEqual(crops.season_status("Planned", ["In Progress", "Pending"]), "Active")
		self.assertEqual(crops.season_status("Completed", ["Done"]), "Completed")
		self.assertEqual(crops.season_status("Cancelled", ["In Progress"]), "Cancelled")


def season(status="Active", end="2026-06-28", tasks=None):
	return {
		"name": "CS-2026-00001",
		"title": "Maize 2026",
		"status": status,
		"end_date": end,
		"tasks": tasks or [],
	}


def task(idx, status, start, end):
	return {
		"idx": idx,
		"task_name": f"Task {idx}",
		"planned_start": start,
		"planned_end": end,
		"status": status,
	}


class TestFindings(unittest.TestCase):
	def test_overdue_tasks(self):
		out = crops.findings(
			[
				season(
					tasks=[
						task(1, "Done", "2026-03-01", "2026-03-02"),
						task(2, "Pending", "2026-03-05", "2026-03-06"),
						task(3, "In Progress", "2026-03-05", "2026-03-10"),
						task(4, "Pending", "2026-04-01", "2026-04-02"),
						task(5, "Stopped", "2026-03-01", "2026-03-01"),
					]
				)
			],
			date(2026, 3, 8),
		)
		# A Stopped task's run was aborted, so its work is still owed.
		self.assertEqual(
			[f["rule_key"] for f in out],
			["crop-season-overdue:CS-2026-00001:2", "crop-season-overdue:CS-2026-00001:5"],
		)
		self.assertEqual((out[0]["category"], out[0]["severity"]), ("Schedule", "Warning"))
		self.assertEqual(out[0]["reference_doctype"], "Crop Season")

	def test_finished_season_ready_to_close(self):
		done = [task(1, "Done", "2026-03-01", "2026-03-02")]
		self.assertEqual(
			[f["rule_key"] for f in crops.findings([season(tasks=done)], "2026-07-01")],
			["crop-season-close:CS-2026-00001"],
		)
		self.assertEqual(crops.findings([season(tasks=done)], "2026-06-01"), [])
		stopped = [*done, task(2, "Stopped", "2026-06-01", "2026-06-02")]
		self.assertNotIn(
			"crop-season-close:CS-2026-00001",
			[f["rule_key"] for f in crops.findings([season(tasks=stopped)], "2026-07-01")],
		)

	def test_planned_season_due_to_start(self):
		tasks = [task(1, "Pending", "2026-03-01", "2026-03-05")]
		keys = [f["rule_key"] for f in crops.findings([season("Planned", tasks=tasks)], "2026-03-01")]
		self.assertEqual(keys, ["crop-season-start:CS-2026-00001"])
		self.assertEqual(crops.findings([season("Planned", tasks=tasks)], "2026-02-28"), [])
		undated = [task(1, "Pending", None, None)]
		self.assertEqual(crops.findings([season("Planned", tasks=undated)], "2026-03-01"), [])

	def test_closed_seasons_are_quiet(self):
		tasks = [task(1, "Pending", "2026-03-01", "2026-03-02")]
		for status in ("Completed", "Cancelled"):
			self.assertEqual(crops.findings([season(status, tasks=tasks)], "2026-12-01"), [])

	def test_overdue_key_follows_the_task_row(self):
		row = {**task(1, "Pending", "2026-03-01", "2026-03-02"), "name": "row-plant"}
		out = crops.findings([season(tasks=[row])], "2026-03-08")
		self.assertEqual(out[0]["rule_key"], "crop-season-overdue:CS-2026-00001:row-plant")


if __name__ == "__main__":
	unittest.main()
