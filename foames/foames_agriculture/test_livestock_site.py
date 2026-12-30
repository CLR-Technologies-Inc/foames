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

"""Livestock and the farm cycle on a site: livestock groups with animals, placements and care tasks run
as work instructions, feed and manure transfers with their lots, the farm cycle summary and the daily
livestock check."""

import frappe
from frappe.utils import add_days, getdate

from foames.foames_agriculture import herds
from foames.foames_agriculture.test_agriculture_site import make_season, make_zone, square
from foames.foames_mes.doctype.work_instruction_run import test_work_instruction_run as wi_tests
from foames.foames_mes.doctype.work_instruction_run.work_instruction_run import abort_run
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import as_user, make_user

OPERATOR = "herd-operator@example.com"
READER = "herd-reader@example.com"


def make_group(name="T-HERD Dairy", **values):
	return frappe.get_doc(
		{
			"doctype": "Livestock Group",
			"group_name": name,
			"species": "Cattle",
			"purpose": "Dairy",
			**values,
		}
	).insert()


def make_plan(name, use="Harvest", interval=0, period=365):
	return frappe.get_doc(
		{
			"doctype": "Crop Plan",
			"plan_name": name,
			"crop": name,
			"crop_use": use,
			"period_days": period,
			"raw_manure_interval_days": interval,
			"tasks": [{"task_name": "Harvest", "start_day": period, "end_day": period}],
		}
	).insert()


def transfer(kind, group, **values):
	return frappe.get_doc(
		{"doctype": "Farm Transfer", "transfer_type": kind, "livestock_group": group, **values}
	).insert()


class TestLivestockGroup(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.plot = make_zone("T-HERD Coffee Plot", boundary=square(0, 0))
		self.shed = make_zone("T-HERD Shed", zone_type="Animal Housing", floor_area=100)

	def test_head_count_tlu_lot_and_current_placement(self):
		today = getdate()
		group = make_group(
			animals=[
				{"tag_id": "UG-001", "sex": "Female"},
				{"tag_id": "UG-002"},
				{"tag_id": "UG-003", "status": "Sold"},
			],
			placements=[
				{
					"placement_type": "Grazing",
					"facility_zone": self.plot.name,
					"from_date": add_days(today, -10),
				},
				{
					"placement_type": "Housing",
					"facility_zone": self.shed.name,
					"from_date": add_days(today, -10),
				},
			],
		)
		self.assertEqual(group.head_count, 2)
		self.assertEqual(group.tlu_per_head, 0.7)
		self.assertAlmostEqual(group.total_tlu, 1.4)
		self.assertEqual(group.lot_id, group.name)
		self.assertEqual(group.current_zone, self.plot.name)
		self.assertAlmostEqual(group.current_stocking_rate, round(1.4 / 1.2364, 2), places=2)
		self.assertAlmostEqual(group.placements[1].area_ha, 0.01)

	def test_flock_without_tags_keeps_its_entered_count_and_factor(self):
		flock = make_group(
			"T-HERD Layers", species="Poultry", purpose="Eggs", head_count=200, tlu_per_head=0.015
		)
		self.assertEqual((flock.head_count, flock.total_tlu), (200, 3.0))

	def test_refusals(self):
		make_group(animals=[{"tag_id": "UG-101"}])
		# An active tag in another group, an overlapping grazing placement and a lot another record holds.
		with self.assertRaises(frappe.ValidationError):
			make_group("T-HERD Other", animals=[{"tag_id": "UG-101"}])
		with self.assertRaises(frappe.ValidationError):
			make_group(
				"T-HERD Overlap",
				placements=[
					{"facility_zone": self.plot.name, "from_date": "2026-01-01"},
					{"facility_zone": self.shed.name, "from_date": "2026-02-01"},
				],
			)
		plan = make_plan("T-HERD Coffee")
		season = make_season(plan.name, plots=[self.plot.name])
		with self.assertRaises(frappe.ValidationError):
			make_group("T-HERD Lot", lot_id=season.lot_id)

	def test_species_change_takes_the_new_factor_and_keeps_a_set_one(self):
		group = make_group("T-HERD Switch")
		self.assertEqual(group.tlu_per_head, 0.7)
		group.species = "Goat"
		group.save()
		self.assertEqual(group.tlu_per_head, 0.1)
		group.tlu_per_head = 0.12
		group.save()
		group.species = "Sheep"
		group.save()
		self.assertEqual(group.tlu_per_head, 0.12)
		# A factor entered with the new species stays, even when it equals the old species' default.
		group.species = "Cattle"
		group.tlu_per_head = 0.1
		group.save()
		self.assertEqual(group.tlu_per_head, 0.1)

	def test_daily_check_refreshes_the_current_placement(self):
		today = getdate()
		group = make_group(
			"T-HERD Rotate",
			placements=[
				{
					"facility_zone": self.plot.name,
					"from_date": add_days(today, -10),
					"to_date": add_days(today, 1),
				},
				{
					"facility_zone": self.shed.name,
					"from_date": add_days(today, 2),
					"placement_type": "Housing",
				},
			],
		)
		self.assertEqual(group.current_zone, self.plot.name)
		frappe.db.set_value("Livestock Placement", group.placements[0].name, "to_date", add_days(today, -1))
		frappe.db.set_value("Livestock Placement", group.placements[1].name, "from_date", today)
		herds.check_livestock()
		group.reload()
		self.assertEqual(group.current_zone, self.shed.name)

	def test_moved_out_tag_may_join_another_group(self):
		first = make_group(animals=[{"tag_id": "UG-201"}])
		first.animals[0].status = "Moved Out"
		first.save()
		second = make_group("T-HERD Second", animals=[{"tag_id": "UG-201"}])
		self.assertEqual(second.head_count, 1)


class TestCareTasks(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		make_user(OPERATOR, "FoaMES Operator")
		make_user(READER, "FoaMES Safety")
		self.instruction = wi_tests.make_instruction(code="T-HERD-VACCINATE")

	def test_care_task_runs_as_a_work_instruction_and_follows_it(self):
		today = getdate()
		group = make_group(
			tasks=[
				{
					"task_name": "Vaccinate",
					"work_instruction": self.instruction.name,
					"planned_start": today,
					"planned_end": today,
				},
				{"task_name": "Weigh", "planned_start": today, "planned_end": today},
			]
		)
		with as_user(OPERATOR):
			out = herds.start_care_task(group.name, 1)
		run = out["run"]["name"]
		group.reload()
		self.assertEqual((group.tasks[0].status, group.tasks[0].work_instruction_run), ("In Progress", run))
		self.assertEqual(group.status, "Active")
		with self.assertRaises(frappe.ValidationError):
			herds.start_care_task(group.name, 1)
		with self.assertRaises(frappe.ValidationError):
			herds.start_care_task(group.name, 2)  # no work instruction
		abort_run(run, "Animal unwell")
		group.reload()
		self.assertEqual(group.tasks[0].status, "Stopped")
		group.tasks[0].planned_end = add_days(today, 3)
		with self.assertRaises(frappe.ValidationError):
			group.save()
		with as_user(READER), self.assertRaises(frappe.PermissionError):
			herds.start_care_task(group.name, 1)

	def test_daily_check_raises_overdue_and_unplaced_suggestions(self):
		today = getdate()
		zone = make_zone("T-HERD Pasture", zone_type="Pasture", boundary=square(0.01, 0.01))
		group = make_group(
			tasks=[
				{
					"task_name": "Deworm",
					"planned_start": add_days(today, -5),
					"planned_end": add_days(today, -2),
				}
			],
			placements=[
				{
					"facility_zone": zone.name,
					"from_date": add_days(today, -30),
					"to_date": add_days(today, -1),
				}
			],
		)
		names = herds.check_livestock()
		keys = set(frappe.get_all("Agent Suggestion", filters={"name": ["in", names]}, pluck="rule_key"))
		self.assertIn(f"livestock-overdue:{group.name}:{group.tasks[0].name}", keys)
		self.assertIn(f"livestock-unplaced:{group.name}:{add_days(today, -1).isoformat()}", keys)


class TestFarmTransfer(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		make_user(OPERATOR, "FoaMES Operator")
		self.plot = make_zone("T-CYCLE Coffee Plot", boundary=square(0, 0))
		self.other = make_zone("T-CYCLE Other Plot", boundary=square(0.01, 0.01))
		self.coffee = make_season(
			make_plan("T-CYCLE Coffee", interval=120).name, start="2026-01-01", plots=[self.plot.name]
		)
		self.forage = make_season(
			make_plan("T-CYCLE Napier", use="Forage", period=90).name,
			start="2026-01-01",
			plots=[self.plot.name],
		)
		self.group = make_group("T-CYCLE Herd", lot_id="T-CYCLE-HERD")

	def test_forage_and_coffee_share_a_plot(self):
		self.assertEqual(self.forage.crop_use, "Forage")
		self.assertEqual(self.coffee.crop_use, "Harvest")
		self.assertEqual(self.forage.plots[0].facility_zone, self.coffee.plots[0].facility_zone)

	def test_feed_and_manure_lots_and_cycle_summary(self):
		with as_user(OPERATOR):
			feed = transfer("Feed", self.group.name, crop_season=self.forage.name, quantity=0.6, uom="t")
		self.assertEqual(feed.facility_zone, self.plot.name)
		self.assertEqual((feed.source_lot, feed.destination_lot), (self.forage.lot_id, "T-CYCLE-HERD"))
		self.assertEqual(feed.quantity_kg, 600)
		meal = frappe.get_doc(
			{
				"doctype": "External Reference",
				"erp_system": "ERPNext",
				"reference_type": "Item",
				"external_id": "T-CYCLE-DAIRY-MEAL",
			}
		).insert()
		bought = transfer("Feed", self.group.name, item=meal.name, quantity=200)
		self.assertEqual((bought.source_lot, bought.facility_zone), (meal.name, None))
		manure = transfer(
			"Manure",
			self.group.name,
			crop_season=self.coffee.name,
			quantity=2000,
			composted=1,
			nitrogen_kg=12,
			transfer_date="2026-06-01",
		)
		self.assertEqual((manure.source_lot, manure.destination_lot), ("T-CYCLE-HERD", self.coffee.lot_id))
		out = herds.farm_cycle(livestock_group=self.group.name)
		herd = out["groups"][self.group.name]
		self.assertEqual((herd["farm_feed_kg"], herd["bought_feed_kg"], herd["manure_kg"]), (600, 200, 2000))
		coffee = {r["name"]: r for r in out["fields"]}[self.coffee.name]
		self.assertAlmostEqual(coffee["manure_kg_per_ha"], round(2000 / self.coffee.total_area_ha, 1))
		# The feed transfers fall on today and the manure on 1 June, so a window from tomorrow holds none.
		self.assertEqual(
			herds.farm_cycle(from_date=str(add_days(getdate(), 1)), livestock_group=self.group.name)[
				"transfers"
			],
			0,
		)

	def test_refusals_and_raw_manure_warning(self):
		with self.assertRaises(frappe.ValidationError):
			transfer("Manure", self.group.name, quantity=100)  # no destination
		with self.assertRaises(frappe.ValidationError):
			transfer(
				"Feed",
				self.group.name,
				crop_season=self.forage.name,
				facility_zone=self.other.name,
				quantity=5,
			)
		with self.assertRaises(frappe.ValidationError):
			transfer("Feed", self.group.name, crop_season=self.forage.name, quantity=0)
		with self.assertRaises(frappe.ValidationError):
			make_plan("T-CYCLE Negative", interval=-5)
		frappe.local.message_log = []
		transfer(
			"Manure", self.group.name, crop_season=self.coffee.name, quantity=100, transfer_date="2026-11-01"
		)
		self.assertTrue(any("Raw manure" in str(m) for m in frappe.local.message_log))
