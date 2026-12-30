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

"""Livestock and farm cycle pure logic: head counts, TLU, placements, stocking rates, findings, feed
and manure transfers and their totals. No site needed."""

import unittest
from datetime import date

from foames.foames_agriculture import cycle, livestock


def placement(zone, first, last=None, kind="Grazing", head=None):
	return {
		"facility_zone": zone,
		"placement_type": kind,
		"from_date": first,
		"to_date": last,
		"head_count": head,
	}


class TestHerd(unittest.TestCase):
	def test_tlu_factor_from_species_or_override(self):
		self.assertEqual(livestock.tlu_factor("Cattle"), 0.7)
		self.assertEqual(livestock.tlu_factor("Goat"), 0.1)
		self.assertEqual(livestock.tlu_factor("Cattle", 0.5), 0.5)
		self.assertEqual(livestock.tlu_factor("Bees"), 0.0)

	def test_head_count_counts_active_animals_or_takes_the_entered_count(self):
		animals = [{"tag_id": "A1"}, {"tag_id": "A2", "status": "Sold"}, {"tag_id": "A3", "status": "Active"}]
		self.assertEqual(livestock.head_count(animals, 10), 2)
		self.assertEqual(livestock.head_count([], 40), 40)
		self.assertEqual(livestock.head_count([], None), 0)

	def test_animal_errors(self):
		self.assertEqual(livestock.animal_errors([{"tag_id": "A1"}, {"tag_id": "a1", "status": "Sold"}]), [])
		errors = livestock.animal_errors(
			[
				{"tag_id": "A1"},
				{"tag_id": "a1"},
				{"tag_id": " "},
				{"tag_id": "B", "birth_date": "2026-05-01", "status_date": "2026-04-01"},
			]
		)
		self.assertEqual(len(errors), 3)
		self.assertIn("a1 is listed twice", errors[0])
		self.assertIn("row 3", errors[1])
		self.assertIn("before the birth date", errors[2])

	def test_grazing_and_housing_may_overlap_but_not_two_of_one_kind(self):
		ok = [
			placement("Plot 1", "2026-01-01", "2026-01-31"),
			placement("Plot 2", "2026-02-01"),
			placement("Shed", "2026-01-01", kind="Housing"),
		]
		self.assertEqual(livestock.placement_errors(ok), [])
		clash = [placement("Plot 1", "2026-01-01"), placement("Plot 2", "2026-02-01")]
		self.assertEqual(len(livestock.placement_errors(clash)), 1)
		touching = [placement("Plot 1", "2026-01-01", "2026-02-01"), placement("Plot 2", "2026-02-01")]
		self.assertIn("overlap", livestock.placement_errors(touching)[0])
		bad = [placement("Plot 1", "2026-02-01", "2026-01-01"), placement("Plot 2", None, head=-1)]
		errors = livestock.placement_errors(bad)
		self.assertEqual(len(errors), 3)

	def test_current_placements_grazing_first(self):
		rows = [
			placement("Shed", "2026-01-01", kind="Housing"),
			placement("Plot 1", "2026-01-01", "2026-01-31"),
			placement("Plot 2", "2026-02-01"),
		]
		self.assertEqual(
			[r["facility_zone"] for r in livestock.current_placements(rows, "2026-01-15")], ["Plot 1", "Shed"]
		)
		self.assertEqual(
			[r["facility_zone"] for r in livestock.current_placements(rows, date(2026, 3, 1))],
			["Plot 2", "Shed"],
		)
		self.assertEqual(livestock.current_placements(rows, "2025-12-31"), [])

	def test_stocking_rate(self):
		self.assertEqual(livestock.stocking_rate(2.1, 1.5), 1.4)
		self.assertEqual(livestock.stocking_rate(2.1, 0), 0.0)
		self.assertEqual(livestock.stocking_rate(2.1, None), 0.0)


class TestHerdFindings(unittest.TestCase):
	def group(self, **values):
		return {
			"name": "LG-1",
			"title": "Dairy herd",
			"status": "Active",
			"tasks": [],
			"placements": [],
			**values,
		}

	def test_overdue_care_task_is_a_warning_on_the_group(self):
		task = {
			"name": "row-1",
			"idx": 1,
			"task_name": "Deworm",
			"planned_end": "2026-03-01",
			"status": "Pending",
		}
		out = livestock.findings([self.group(tasks=[task])], "2026-03-05")
		self.assertEqual(len(out), 1)
		self.assertEqual(out[0]["rule_key"], "livestock-overdue:LG-1:row-1")
		self.assertEqual(out[0]["reference_doctype"], "Livestock Group")
		self.assertEqual(out[0]["severity"], "Warning")
		task["status"] = "Done"
		self.assertEqual(livestock.findings([self.group(tasks=[task])], "2026-03-05"), [])

	def test_group_without_a_current_placement(self):
		rows = [
			placement("Plot 1", "2026-01-01", "2026-01-31"),
			placement("Plot 2", "2026-02-01", "2026-02-28"),
		]
		out = livestock.findings([self.group(placements=rows)], "2026-03-02")
		self.assertEqual([f["rule_key"] for f in out], ["livestock-unplaced:LG-1:2026-02-28"])
		self.assertIn("Plot 2", out[0]["suggestion"])
		self.assertEqual(livestock.findings([self.group(placements=rows)], "2026-02-10"), [])
		# A group with no placements recorded, a future placement only, or a closed group raises nothing.
		self.assertEqual(livestock.findings([self.group()], "2026-03-02"), [])
		future = [placement("Plot 1", "2026-04-01")]
		self.assertEqual(livestock.findings([self.group(placements=future)], "2026-03-02"), [])
		self.assertEqual(livestock.findings([self.group(placements=rows, status="Closed")], "2026-03-02"), [])


class TestTransfers(unittest.TestCase):
	def test_to_kg(self):
		self.assertEqual(cycle.to_kg(2, "t"), 2000.0)
		self.assertEqual(cycle.to_kg(500, "g"), 0.5)
		self.assertEqual(cycle.to_kg(10, " KG "), 10.0)
		self.assertEqual(cycle.to_kg(10, None), 10.0)
		self.assertAlmostEqual(cycle.to_kg(1, "lb"), 0.454, places=3)
		self.assertIsNone(cycle.to_kg(3, "bags"))

	def test_transfer_errors(self):
		feed = {"transfer_type": "Feed", "livestock_group": "G", "quantity": 50, "crop_season": "CS-1"}
		self.assertEqual(cycle.transfer_errors(feed, ["Plot 1"]), [])
		self.assertEqual(cycle.transfer_errors({**feed, "crop_season": None, "item": "Dairy meal"}), [])
		self.assertIn("Feed comes from", cycle.transfer_errors({**feed, "crop_season": None})[0])
		manure = {"transfer_type": "Manure", "livestock_group": "G", "quantity": 1, "item": "x"}
		self.assertIn("Manure goes onto", cycle.transfer_errors(manure)[0])
		wrong_plot = {**feed, "facility_zone": "Plot 9"}
		self.assertIn("not a plot", cycle.transfer_errors(wrong_plot, ["Plot 1"])[0])
		# A season without plots holds no plot, so any named plot is refused.
		self.assertIn("not a plot", cycle.transfer_errors(wrong_plot, [])[0])
		errors = cycle.transfer_errors({"transfer_type": "Bedding", "quantity": 0, "nitrogen_kg": -1})
		self.assertEqual(len(errors), 4)

	def test_lots_run_from_source_to_destination(self):
		feed = {"transfer_type": "Feed", "facility_zone": "Plot 1"}
		self.assertEqual(cycle.lots(feed, "ROW-01", "HERD"), ("ROW-01", "HERD"))
		self.assertEqual(cycle.lots(feed, None, "HERD"), ("Plot 1", "HERD"))
		self.assertEqual(
			cycle.lots({"transfer_type": "Feed", "item": "Dairy meal"}, None, "HERD"), ("Dairy meal", "HERD")
		)
		self.assertEqual(cycle.lots({"transfer_type": "Manure"}, "ROW-01", "HERD"), ("HERD", "ROW-01"))

	def test_raw_manure_warning(self):
		self.assertIn("needs 120 days", cycle.raw_manure_warning("2026-09-01", False, "2026-12-01", 120))
		self.assertIsNone(cycle.raw_manure_warning("2026-07-01", False, "2026-12-01", 120))
		self.assertIsNone(cycle.raw_manure_warning("2026-09-01", True, "2026-12-01", 120))
		self.assertIsNone(cycle.raw_manure_warning("2026-09-01", False, "2026-12-01", 0))
		self.assertIsNone(cycle.raw_manure_warning("2026-09-01", False, None, 120))

	def test_cycle_summary(self):
		transfers = [
			{"transfer_type": "Feed", "livestock_group": "HERD", "crop_season": "FORAGE", "quantity_kg": 600},
			{"transfer_type": "Feed", "livestock_group": "HERD", "item": "Dairy meal", "quantity_kg": 200},
			{
				"transfer_type": "Manure",
				"livestock_group": "HERD",
				"crop_season": "COFFEE",
				"quantity_kg": 2000,
				"nitrogen_kg": 10,
				"phosphorus_kg": 2,
				"potassium_kg": 8,
			},
			{
				"transfer_type": "Manure",
				"livestock_group": "HERD",
				"facility_zone": "Plot 2",
				"quantity_kg": 500,
			},
		]
		out = cycle.cycle_summary(transfers, {"COFFEE": 0.5, "FORAGE": 0.5}, {"Plot 2": 0})
		herd = out["groups"]["HERD"]
		self.assertEqual((herd["farm_feed_kg"], herd["bought_feed_kg"], herd["manure_kg"]), (600, 200, 2500))
		self.assertEqual(herd["farm_feed_share"], 0.75)
		fields = {(r["doctype"], r["name"]): r for r in out["fields"]}
		coffee = fields[("Crop Season", "COFFEE")]
		self.assertEqual(coffee["manure_kg_per_ha"], 4000.0)
		self.assertEqual(coffee["nitrogen_kg_per_ha"], 20.0)
		self.assertEqual(fields[("Crop Season", "FORAGE")]["feed_out_kg"], 600)
		self.assertEqual(fields[("Crop Season", "FORAGE")]["manure_kg"], 0)
		self.assertNotIn("manure_kg_per_ha", fields[("Facility Zone", "Plot 2")])
		self.assertEqual(cycle.cycle_summary([]), {"groups": {}, "fields": []})
