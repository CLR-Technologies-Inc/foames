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

"""Check that fallback plans cannot become fictional production evidence."""

import copy
import json
import unittest

from build import SCENARIO_IDS, make_scenario
from explorer import build_explorer
from filling import LINE_ASSET, LINE_INSTRUCTION, MANUAL_ASSET, MANUAL_INSTRUCTION


class FillingPlanTests(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.scenarios = [make_scenario(kind) for kind in SCENARIO_IDS]
		cls.explorer = build_explorer(cls.scenarios)
		cls.assets = {row["id"]: row for row in cls.explorer["assets"]}
		cls.instructions = {row["id"]: row for row in cls.explorer["work_instructions"]}

	def test_routes_rejoin_at_shared_release_and_review_controls(self):
		plan = self.explorer["filling_line"]
		self.assertEqual(plan["stage_id"], "packaging")
		self.assertEqual(plan["upstream_record_id"], "DEMO-ROAST-01")
		self.assertEqual(plan["output_record_id"], "DEMO-PACK-01")
		self.assertEqual([r["id"] for r in plan["routes"]], ["line", "manual"])
		for route in plan["routes"]:
			self.assertEqual([s["id"] for s in route["steps"]], ["release", "prepare", "dose", "fill", "seal", "reconcile"])
			self.assertEqual([s["id"] for s in route["steps"] if s["shared"]], ["release", "reconcile"])
			self.assertTrue(all(step["action"] and step["evidence"] for step in route["steps"]))
			asset, instruction = self.assets[route["asset_id"]], self.instructions[route["instruction_id"]]
			self.assertIn(instruction["id"], asset["work_instruction_ids"])
			self.assertEqual(instruction["asset_ids"], [asset["id"]])
			self.assertEqual(instruction["document"]["machine"], asset["document"]["name"])
		for position in (0, -1):
			self.assertEqual(plan["routes"][0]["steps"][position], plan["routes"][1]["steps"][position])

	def test_manual_station_cannot_inherit_line_telemetry_or_cycle_time(self):
		self.assertEqual(len(self.assets), len(self.explorer["assets"]))
		manual, line = self.assets[MANUAL_ASSET], self.assets[LINE_ASSET]
		self.assertEqual(manual["document"]["doctype"], "Machine")
		self.assertEqual(manual["document"]["status"], "Unknown")
		self.assertNotIn("source_id", manual["document"])
		self.assertNotIn("ideal_cycle_seconds", manual["document"])
		self.assertEqual(manual["signals"], [])
		self.assertEqual(line["document"]["ideal_cycle_seconds"], 6)
		self.assertEqual(line["document"]["source_id"], "demo-coffee-packager")
		for asset in self.assets.values():
			for signal in asset["signals"]:
				if signal["id"].startswith("packager-"):
					self.assertEqual(asset["id"], LINE_ASSET)

	def test_new_instructions_capture_evidence_without_evaluations_or_approval(self):
		for identity in (LINE_INSTRUCTION, MANUAL_INSTRUCTION):
			instruction = self.instructions[identity]
			document = instruction["document"]
			self.assertEqual(document["status"], "Draft")
			self.assertNotIn("released_by", document)
			self.assertNotIn("released_at", document)
			self.assertEqual(instruction["sample_evaluations"], dict.fromkeys(SCENARIO_IDS))
			self.assertEqual({s["unit"] for s in document["steps"] if s["capture"] == "Number"}, {"g", "bags", "kg"})
			self.assertTrue(all(not s["post_measurement"] for s in document["steps"]))
			quality_checks = [s for s in document["steps"] if s["capture"] == "Pass/Fail"]
			self.assertEqual(len(quality_checks), 3)
			self.assertTrue(all(s["stop_on_fail"] and s["sign_off_role"] == "FoaMES Quality" for s in quality_checks))

	def test_hold_and_review_do_not_become_manual_work(self):
		statuses = self.explorer["filling_line"]["scenario_status"]
		self.assertEqual({key: value["state"] for key, value in statuses.items()}, {
			"normal": "recorded", "moisture_hold": "not_reached", "network_gap": "review",
			"recall": "review", "espresso_pid": "recorded",
		})
		self.assertTrue(all(row["manual_output_recorded"] is False for row in statuses.values()))
		for asset in (self.assets[LINE_ASSET], self.assets[MANUAL_ASSET]):
			self.assertTrue(all(not signal["scenarios"]["moisture_hold"] for signal in asset["signals"]))

	def test_plans_preserve_every_scenario_and_machine_loss(self):
		scenarios = copy.deepcopy(self.scenarios)
		before = json.dumps(scenarios, sort_keys=True)
		explorer = build_explorer(scenarios)
		self.assertEqual(json.dumps(scenarios, sort_keys=True), before)
		gap = next(s for s in scenarios if s["id"] == "network_gap")
		self.assertEqual(gap["oee"]["good_count"], 450)
		self.assertEqual(gap["oee"]["ledger"]["unknown_minutes"], 10)
		self.assertEqual(gap["counter_readings"]["good"], [10000, 10450])
		balance = next(b for b in gap["mass_balance"] if b["stage"] == "packaging")
		self.assertEqual(balance["other_streams_kg"]["unfilled_inventory"], 25)
		explorer["filling_line"]["routes"][0]["steps"][0]["action"] = "Changed presentation copy"
		self.assertEqual(json.dumps(scenarios, sort_keys=True), before)
		self.assertNotEqual(build_explorer(scenarios)["filling_line"]["routes"][0]["steps"][0]["action"], "Changed presentation copy")


if __name__ == "__main__":
	unittest.main()
