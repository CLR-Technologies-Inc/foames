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

"""Checks of the demo's pure parts, run without a Frappe site:

    python -m unittest discover -s deploy/demo/foames_demo -t deploy/demo/foames_demo

The site parts are checked end to end by .github/workflows/demo.yml.
"""

import ast
import json
import unittest
from datetime import datetime
from pathlib import Path

from foames_demo import coffee, lockdown

REPO = Path(__file__).resolve().parents[4]
EXAMPLE = REPO / "examples" / "coffee"


def _doctype_fields(doctype: str) -> set[str]:
	scrub = doctype.lower().replace(" ", "_")
	matches = list((REPO / "foames").glob(f"*/doctype/{scrub}/{scrub}.json"))
	if len(matches) != 1:
		raise AssertionError(f"Expected one definition of {doctype}, found {matches}")
	return {f["fieldname"] for f in json.loads(matches[0].read_text(encoding="utf-8"))["fields"]}


def _check_fields(test, document: dict) -> None:
	fields = _doctype_fields(document["doctype"])
	for key, value in document.items():
		if key in ("doctype", "name"):
			continue
		test.assertIn(key, fields, f"{document['doctype']} has no field {key}")
		if isinstance(value, list):
			for row in value:
				_check_fields(test, row)


class CoffeeRecordsTest(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.data = coffee.load_build(EXAMPLE).build_data()
		cls.records = coffee.coffee_records(cls.data)

	def test_every_record_uses_real_fields(self):
		for document in self.records:
			with self.subTest(document=document["name"]):
				_check_fields(self, document)

	def test_records_follow_the_insert_order(self):
		positions = [coffee.DOCTYPE_ORDER.index(d["doctype"]) for d in self.records]
		self.assertEqual(positions, sorted(positions))

	def test_the_story_is_all_there(self):
		names = {d["name"] for d in self.records}
		for name in (
			"DEMO-ASSET-LAND",
			coffee.PACKAGING_MACHINE,
			"DEMO-WI-HARVEST",
			"DEMO-CROP-SEASON",
			"DEMO-DAIRY-GROUP",
			"DEMO-NPI-ARABICA",
			"DEMO-VP-ARABICA-IQ",
		):
			self.assertIn(name, names)

	def test_links_between_records_resolve(self):
		names = {d["name"] for d in self.records}
		for document in self.records:
			for field in ("machine", "zone", "crop_plan", "facility_zone", "livestock_group", "crop_season"):
				target = document.get(field)
				if target:
					self.assertIn(target, names, f"{document['name']}.{field}")

	def test_json_values_become_text_for_frappe(self):
		plot = {d["name"]: d for d in self.records}["DEMO-ASSET-LAND"]
		self.assertIsInstance(plot["boundary"], dict)
		values = coffee.as_frappe_values(plot)
		self.assertEqual(json.loads(values["boundary"]), plot["boundary"])
		season = coffee.as_frappe_values({d["name"]: d for d in self.records}["DEMO-CROP-SEASON"])
		self.assertIsInstance(season["tasks"], list)
		for document in self.records:
			for value in coffee.as_frappe_values(document).values():
				self.assertNotIsInstance(value, dict)

	def test_records_are_copies(self):
		first = coffee.coffee_records(self.data)
		first[0]["name"] = "changed"
		self.assertNotEqual(coffee.coffee_records(self.data)[0]["name"], "changed")


class PackagingReplayTest(unittest.TestCase):
	def setUp(self):
		self.replay = coffee.scenario(coffee.load_build(EXAMPLE).build_data())
		self.end = datetime(2027, 1, 1, 12, 0)
		self.events = coffee.packaging_events(self.replay, self.end)

	def test_window_matches_the_ledger(self):
		ledger = self.replay["oee"]["ledger"]
		states = [(e["timestamp"], e["state"]) for e in self.events if e["event_type"] == "State"]
		self.assertEqual(states[0][1], "Running")
		self.assertEqual((self.end - states[0][0]).total_seconds() / 60, ledger["planned_minutes"])
		self.assertEqual((states[1][0] - states[0][0]).total_seconds() / 60, ledger["run_minutes"])
		self.assertTrue(all(self.end - e["timestamp"] <= self.end - states[0][0] for e in self.events))

	def test_counter_differences_are_the_replay_counts(self):
		counts = {}
		for event in self.events:
			if event["event_type"] == "Count":
				counts.setdefault(event["counter_name"], []).append(event["counter_value"])
		self.assertEqual(counts["good"][-1] - counts["good"][0], self.replay["oee"]["good_count"])
		self.assertEqual(counts["scrap"][-1] - counts["scrap"][0], self.replay["oee"]["scrap_count"])

	def test_counts_fall_inside_the_oee_window(self):
		start = coffee.replay_times(self.replay, self.end)[0]
		for event in self.events:
			if event["event_type"] == "Count":
				self.assertTrue(start <= event["timestamp"] < self.end)

	def test_downtime_keeps_planned_and_unplanned_minutes(self):
		ledger = self.replay["oee"]["ledger"]
		records = coffee.packaging_downtime(self.replay, self.end)
		minutes = {r["reason"]: (r["end_time"] - r["start_time"]).total_seconds() / 60 for r in records}
		self.assertEqual(minutes[coffee.PLANNED_REASON], ledger["planned_downtime_minutes"])
		self.assertEqual(minutes[coffee.UNPLANNED_REASON], ledger["unplanned_downtime_minutes"])
		planned = {r["code"]: r["counts_as_planned"] for r in coffee.DOWNTIME_REASONS}
		self.assertEqual(planned, {coffee.PLANNED_REASON: 1, coffee.UNPLANNED_REASON: 0})
		for document in [
			*records,
			*coffee.DOWNTIME_REASONS,
			coffee.packaging_oee_period(self.replay, self.end),
		]:
			_check_fields(self, document)

	def test_oee_period_spans_the_window(self):
		period = coffee.packaging_oee_period(self.replay, self.end)
		self.assertEqual(period["to_time"], self.end)
		minutes = (period["to_time"] - period["from_time"]).total_seconds() / 60
		self.assertEqual(minutes, period["planned_minutes"])

	def test_events_are_keyed_and_ordered(self):
		keys = [e["event_key"] for e in self.events]
		self.assertEqual(len(keys), len(set(keys)))
		self.assertTrue(all(k.startswith(coffee.EVENT_KEY_PREFIX) for k in keys))
		times = [e["timestamp"] for e in self.events]
		self.assertEqual(times, sorted(times))
		for event in self.events:
			_check_fields(self, {k: v for k, v in event.items() if k != "timestamp"} | {"timestamp": "x"})


class WorkspaceTest(unittest.TestCase):
	def test_every_shortcut_block_has_a_shortcut(self):
		document = coffee.workspace_document()
		blocks = json.loads(document["content"])
		named = {b["data"]["shortcut_name"] for b in blocks if b["type"] == "shortcut"}
		self.assertEqual(named, {s["label"] for s in document["shortcuts"]})


class LockdownTest(unittest.TestCase):
	def test_upload_rules(self):
		self.assertIsNone(lockdown.upload_problem("plot.PNG", "/files/plot.PNG", 1000))
		self.assertIsNone(lockdown.upload_problem("lot.csv", "/private/files/lot.csv", 2 * 1024 * 1024))
		self.assertIsNotNone(lockdown.upload_problem("big.pdf", "/files/big.pdf", 2 * 1024 * 1024 + 1))
		self.assertIsNotNone(lockdown.upload_problem("page.html", "/files/page.html", 10))
		self.assertIsNotNone(lockdown.upload_problem("logo.svg", "/files/logo.svg", 10))
		self.assertIsNotNone(lockdown.upload_problem("tool.exe", "/files/tool.exe", 10))
		self.assertIsNotNone(lockdown.upload_problem("noextension", "/files/noextension", 10))
		self.assertIsNotNone(lockdown.upload_problem("a.pdf", "https://example.com/a.pdf", None))

	def test_demo_roles_are_foames_roles_without_administration(self):
		tree = ast.parse((REPO / "foames" / "install.py").read_text(encoding="utf-8"))
		roles = next(
			(
				ast.literal_eval(node.value)
				for node in tree.body
				if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "ROLES"
			),
			None,
		)
		self.assertIsNotNone(roles, "foames/install.py defines ROLES")
		self.assertTrue(set(lockdown.DEMO_ROLES) <= set(roles))
		self.assertFalse(set(lockdown.DEMO_ROLES) & lockdown.BLOCKED_ROLES)

	def test_site_config_mutes_email(self):
		config = lockdown.demo_site_config()
		self.assertEqual(config["mute_emails"], 1)
		self.assertEqual(config["max_file_size"], lockdown.MAX_UPLOAD_BYTES)
		self.assertEqual(config["developer_mode"], 0)


if __name__ == "__main__":
	unittest.main()
