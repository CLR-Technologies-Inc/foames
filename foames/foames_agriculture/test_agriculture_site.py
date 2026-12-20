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

"""Agriculture on a site: plot boundaries on Facility Zones, crop plans, crop seasons with their
dated tasks, starting a task as a work-instruction run, following the run, locating a plot and the
daily check."""

import json

import frappe
from frappe.utils import add_days, getdate

from foames.foames_agriculture import seasons
from foames.foames_mes.doctype.work_instruction.work_instruction import new_revision, release
from foames.foames_mes.doctype.work_instruction_run import test_work_instruction_run as wi_tests
from foames.foames_mes.doctype.work_instruction_run.work_instruction_run import abort_run
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import as_user, make_user

OPERATOR = "agri-operator@example.com"
READER = "agri-reader@example.com"
# 0.001 degree at the equator is about 111.2 m, so this square is about 1.24 ha.
SIDE = 0.001


def square(lon, lat, side=SIDE):
	ring = [[lon, lat], [lon + side, lat], [lon + side, lat + side], [lon, lat + side], [lon, lat]]
	return json.dumps(
		{
			"type": "FeatureCollection",
			"features": [
				{"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [ring]}}
			],
		}
	)


def make_zone(name, zone_type="Plot", parent=None, **values):
	doc = frappe.get_doc(
		{
			"doctype": "Facility Zone",
			"zone_name": name,
			"zone_type": zone_type,
			"parent_facility_zone": parent,
			**values,
		}
	)
	return doc.insert()


def make_plan(name="T-AGRI Maize", instruction=None, period=120):
	return frappe.get_doc(
		{
			"doctype": "Crop Plan",
			"plan_name": name,
			"crop": "Maize",
			"variety": "T-hybrid",
			"period_days": period,
			"row_spacing_m": 0.75,
			"plant_spacing_m": 0.2,
			"tasks": [
				{"task_name": "Plant", "work_instruction": instruction, "start_day": 1, "end_day": 2},
				{"task_name": "Scout for pests", "start_day": 30, "end_day": 31},
				{"task_name": "Harvest", "start_day": 115, "end_day": 120},
			],
		}
	).insert()


def make_season(plan, start="2026-03-01", plots=()):
	return frappe.get_doc(
		{
			"doctype": "Crop Season",
			"crop_plan": plan,
			"start_date": start,
			"plots": [
				{"facility_zone": p, "planted_quantity": 60000, "planted_unit": "plants"} for p in plots
			],
		}
	).insert()


class TestPlotBoundary(IntegrationTestCase):
	def test_boundary_area_and_refusal(self):
		zone = make_zone("T-AGRI Plot 1", boundary=square(0, 0))
		self.assertAlmostEqual(zone.boundary_area_ha, 1.2364, places=3)
		zone.boundary = None
		zone.save()
		self.assertEqual(zone.boundary_area_ha, 0)
		zone.boundary = json.dumps({"type": "Polygon", "coordinates": [[[0, 0], [1, 1], [0, 0]]]})
		with self.assertRaises(frappe.ValidationError):
			zone.save()

	def test_locate_plot_returns_the_most_specific_zone(self):
		field = make_zone("T-AGRI Field", zone_type="Field", is_group=1, boundary=square(0, 0, 0.01))
		make_zone("T-AGRI Plot A", parent=field.name, boundary=square(0, 0))
		make_zone("T-AGRI Plot B", parent=field.name, boundary=square(0.005, 0.005))
		out = seasons.locate_plot(0.0005, 0.0005)
		names = [z["name"] for z in out["zones"] if z["name"].startswith("T-AGRI")]
		self.assertEqual(names, ["T-AGRI Plot A", "T-AGRI Field"])
		self.assertEqual(
			[z for z in seasons.locate_plot(10, 10)["zones"] if z["name"].startswith("T-AGRI")], []
		)
		# Frappe's type check refuses text and None; the range check refuses points off the globe.
		for lon, lat in (("east", 0), (0, None), (181, 0), (0, -91)):
			with self.assertRaises((frappe.ValidationError, TypeError)):
				seasons.locate_plot(lon, lat)


class TestCropPlan(IntegrationTestCase):
	def test_bad_tasks_are_refused(self):
		doc = frappe.get_doc(
			{
				"doctype": "Crop Plan",
				"plan_name": "T-AGRI Bad",
				"crop": "Maize",
				"period_days": 30,
				"tasks": [{"task_name": "Late", "start_day": 20, "end_day": 40}],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			doc.insert()


class TestCropSeason(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		make_user(OPERATOR, "FoaMES Operator")
		make_user(READER, "FoaMES Safety")
		self.instruction = wi_tests.make_instruction(code="T-AGRI-PLANT")
		self.plan = make_plan(instruction=self.instruction.name)
		self.plot = make_zone("T-AGRI Season Plot", boundary=square(0, 0))
		self.block = make_zone("T-AGRI Season Block", zone_type="Outdoor", floor_area=5000)

	def test_season_dates_area_lot_and_tasks(self):
		season = make_season(self.plan.name, plots=[self.plot.name, self.block.name])
		self.assertEqual(getdate(season.end_date), getdate("2026-06-28"))
		self.assertEqual(season.crop, "Maize")
		self.assertEqual(season.title, "T-AGRI Maize 2026-03-01")
		self.assertEqual(season.lot_id, season.name)
		self.assertAlmostEqual(season.total_area_ha, 1.2364 + 0.5, places=3)
		self.assertEqual(
			[(t.task_name, str(t.planned_start), str(t.planned_end), t.status) for t in season.tasks],
			[
				("Plant", "2026-03-01", "2026-03-02", "Pending"),
				("Scout for pests", "2026-03-30", "2026-03-31", "Pending"),
				("Harvest", "2026-06-23", "2026-06-28", "Pending"),
			],
		)
		self.assertEqual(season.status, "Planned")

	def test_duplicate_plot_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			make_season(self.plan.name, plots=[self.plot.name, self.plot.name])

	def test_start_task_links_a_run_and_follows_it(self):
		season = make_season(self.plan.name, plots=[self.plot.name])
		with as_user(OPERATOR):
			out = seasons.start_task(season.name, 1)
		season.reload()
		run = out["run"]["name"]
		self.assertEqual(
			(season.status, season.tasks[0].status, season.tasks[0].work_instruction_run),
			("Active", "In Progress", run),
		)
		with self.assertRaises(frappe.ValidationError):
			seasons.start_task(season.name, 1)
		with self.assertRaises(frappe.ValidationError):
			seasons.start_task(season.name, 2)  # no work instruction
		abort_run(run, "Rain")
		season.reload()
		self.assertEqual(season.tasks[0].status, "Stopped")
		season.tasks[0].work_instruction_run = None
		with self.assertRaises(frappe.ValidationError):
			season.save()
		season.reload()
		again = seasons.start_task(season.name, 1)["run"]["name"]
		season.reload()
		self.assertNotEqual(again, run)
		self.assertEqual(
			(season.tasks[0].status, season.tasks[0].work_instruction_run), ("In Progress", again)
		)

	def test_run_update_sets_only_its_own_tasks(self):
		season = make_season(self.plan.name)
		run = seasons.start_task(season.name, 1)["run"]["name"]
		season.reload()
		# Another run's update, committed before this run's: the season row holds it.
		frappe.db.set_value("Crop Season Task", season.tasks[1].name, "status", "Done")
		abort_run(run, "Rain")
		self.assertEqual(
			frappe.get_all(
				"Crop Season Task",
				filters={"parent": season.name},
				fields=["status"],
				order_by="idx asc",
				pluck="status",
			)[:2],
			["Stopped", "Done"],
		)

	def test_start_task_runs_the_released_revision(self):
		season = make_season(self.plan.name)
		draft = new_revision(self.instruction.name)["name"]
		release(draft)
		self.assertEqual(frappe.db.get_value("Work Instruction", self.instruction.name, "status"), "Obsolete")
		seasons.start_task(season.name, 1)
		season.reload()
		self.assertEqual(season.tasks[0].work_instruction, draft)
		self.assertEqual(
			frappe.db.get_value(
				"Work Instruction Run", season.tasks[0].work_instruction_run, "work_instruction"
			),
			draft,
		)

	def test_started_task_stays_on_the_season(self):
		season = make_season(self.plan.name)
		seasons.start_task(season.name, 1)
		season.reload()
		season.tasks[0].planned_end = "2026-03-20"
		with self.assertRaises(frappe.ValidationError):
			season.save()
		season.reload()
		season.tasks[0].work_instruction_run = None
		with self.assertRaises(frappe.ValidationError):
			season.save()
		season.reload()
		season.set("tasks", season.tasks[1:])
		with self.assertRaises(frappe.ValidationError):
			season.save()
		season.reload()
		season.tasks[1].planned_end = "2026-04-05"
		season.save()
		self.assertEqual(str(season.tasks[1].planned_end), "2026-04-05")

	def test_season_lot_is_unique_and_end_date_keeps_its_plan_length(self):
		season = make_season(self.plan.name)
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					"doctype": "Crop Season",
					"crop_plan": self.plan.name,
					"start_date": "2026-03-01",
					"lot_id": season.lot_id,
				}
			).insert()
		frappe.db.set_value("Crop Plan", self.plan.name, "period_days", 150)
		season.reload()
		season.notes = "Rain delayed scouting."
		season.save()
		self.assertEqual(getdate(season.end_date), getdate("2026-06-28"))
		# A new start date moves the season by the same days and keeps its planned length.
		season.start_date = "2026-03-11"
		season.save()
		self.assertEqual(getdate(season.end_date), getdate("2026-07-08"))

	def test_new_start_date_moves_reordered_pending_tasks(self):
		season = make_season(self.plan.name)
		season.tasks.reverse()
		for idx, row in enumerate(season.tasks, start=1):
			row.idx = idx
		season.save()
		season.start_date = "2026-03-11"
		season.save()
		self.assertEqual(
			sorted((t.task_name, str(t.planned_start)) for t in season.tasks),
			[("Harvest", "2026-07-03"), ("Plant", "2026-03-11"), ("Scout for pests", "2026-04-09")],
		)

	def test_reader_without_run_access_cannot_start(self):
		season = make_season(self.plan.name)
		with as_user(READER), self.assertRaises(frappe.PermissionError):
			seasons.start_task(season.name, 1)

	def test_new_start_date_redates_unstarted_tasks_and_plan_stays_once_started(self):
		season = make_season(self.plan.name)
		seasons.start_task(season.name, 1)
		season.reload()
		season.start_date = "2026-04-01"
		season.save()
		self.assertEqual(str(season.tasks[0].planned_start), "2026-03-01")
		self.assertEqual(str(season.tasks[1].planned_start), "2026-04-30")
		self.assertEqual(getdate(season.end_date), getdate("2026-07-29"))
		other = make_plan(name="T-AGRI Other")
		season.crop_plan = other.name
		with self.assertRaises(frappe.ValidationError):
			season.save()

	def test_daily_check_raises_overdue_and_start_suggestions(self):
		start = add_days(getdate(), -40)
		season = make_season(self.plan.name, start=str(start))
		names = seasons.check_crop_seasons()
		keys = set(frappe.get_all("Agent Suggestion", filters={"name": ["in", names]}, pluck="rule_key"))
		self.assertIn(f"crop-season-start:{season.name}", keys)
		plant, scout, harvest = (row.name for row in season.tasks)
		self.assertIn(f"crop-season-overdue:{season.name}:{plant}", keys)
		self.assertIn(f"crop-season-overdue:{season.name}:{scout}", keys)
		self.assertNotIn(f"crop-season-overdue:{season.name}:{harvest}", keys)
