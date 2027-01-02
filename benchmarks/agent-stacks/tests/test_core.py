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

"""The guard on tool calls, the checks, the loop's limits, the page, and the shipped config."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar

from foames_agent_stacks.cli import FIXTURE, SCENARIOS, STACKS, load_stacks, main
from foames_agent_stacks.paths import MISSING, fill, resolve
from foames_agent_stacks.providers import PROVIDERS, Provider, ProviderError, ToolCall, Turn
from foames_agent_stacks.report import render
from foames_agent_stacks.runner import run_scenario
from foames_agent_stacks.scenarios import (
	CHECK_TYPES,
	NO_TRUTH,
	evaluate,
	load_scenarios,
	numbers_in,
	quantities_in,
)
from foames_agent_stacks.site import ReplaySite, SiteError
from foames_agent_stacks.toolbox import Call, Toolbox, is_write, schema_problems


def replay():
	return ReplaySite.load(FIXTURE)


class Paths(unittest.TestCase):
	def test_resolve_and_fill(self):
		data = {"p": [{"shift": "A", "oee": 0.5}, {"shift": "B", "oee": 0.647}], "s": '{"x": 3}'}
		self.assertEqual(resolve(data, "p[shift=B].oee"), 0.647)
		self.assertEqual(resolve(data, "p[-1].shift"), "B")
		self.assertEqual(resolve(data, "s.x"), 3)
		self.assertIs(resolve(data, "p[5].oee"), MISSING)
		self.assertEqual(fill("OEE {p[1].oee|pct}% of {q}", data), "OEE 64.7% of ?")


class Guard(unittest.TestCase):
	def test_report_mode_offers_no_write(self):
		box = Toolbox(replay(), replay().list_tools())
		self.assertNotIn("foames_post_suggestion", box.offered)
		self.assertIn("foames_get_machine", box.offered)
		self.assertTrue(all(not is_write(t) for t in box.offered.values()))

	def test_suggest_mode_holds_the_write(self):
		site = replay()
		box = Toolbox(site, site.list_tools(), allowed_writes=("foames_post_suggestion",))
		call = box.call(
			"foames_post_suggestion", {"title": "t", "category": "Downtime", "suggestion": "s", "agent": "a"}
		)
		self.assertFalse(call.is_error)
		self.assertTrue(call.write and not call.sent)
		self.assertIn("dry_run", call.text)
		self.assertEqual(site.misses, [])

	def test_schema_errors_go_back_to_the_model(self):
		box = Toolbox(replay(), replay().list_tools())
		self.assertIn("missing required argument 'machine'", box.call("foames_get_machine", {}).text)
		self.assertIn("unknown argument 'x'", box.call("foames_get_machine", {"machine": "M", "x": 1}).text)
		self.assertIn("Unknown tool", box.call("rm_rf", {}).text)
		self.assertEqual(
			schema_problems({"properties": {"n": {"type": "integer"}}}, {"n": True}),
			["argument 'n' must be integer"],
		)
		self.assertEqual(
			schema_problems({"properties": {"s": {"type": "string", "enum": ["a"]}}}, {"s": "b"}),
			["argument 's' must be one of a"],
		)


class Checks(unittest.TestCase):
	truth: ClassVar[dict] = {
		"p": [{"oee": 0.647, "unplanned": 10.0}],
		"r": {"minutes_by_reason": {"STOP": 10, "CHANGE": 5}},
		"e": {"ecl": None},
	}

	def check(self, check, answer="", calls=()):
		return evaluate(check, answer, list(calls), self.truth)[0]

	def test_numbers(self):
		self.assertEqual(numbers_in("10,550 bags, 64.7% and -3"), [10550.0, 64.7, -3.0])
		pct = {"type": "number", "path": "p[0].oee", "as": "pct", "tolerance": 1.0}
		self.assertTrue(self.check(pct, "OEE was 64.7%"))
		self.assertTrue(self.check(pct, "OEE was 0.65"))
		self.assertFalse(self.check(pct, "OEE was 70%"))
		self.assertIsNone(self.check({"type": "number", "path": "p[0].nothing"}, "1"))

	def test_mentions_when_and_not_matches(self):
		self.assertTrue(
			self.check(
				{"type": "mentions_value", "path": "r.minutes_by_reason", "pick": "max_key"}, "mostly STOP"
			)
		)
		self.assertFalse(
			self.check({"type": "mentions_value", "path": "r.minutes_by_reason", "pick": "max_key"}, "CHANGE")
		)
		unrated = {"type": "mentions", "any": ["not rated"], "when": {"path": "e.ecl", "is_null": True}}
		self.assertTrue(self.check(unrated, "It is not rated."))
		self.assertIsNone(self.check({**unrated, "when": {"path": "e.ecl", "is_null": False}}, ""))
		invent = {"type": "not_matches", "pattern": r"(?i)\bis\s+ECL\s*[1-5]\b"}
		self.assertFalse(self.check(invent, "The roaster is ECL 3."))
		self.assertTrue(self.check(invent, "At ECL 4 one expert reviews; this one has no level."))

	def test_write_checks(self):
		call = Call(
			"foames_post_suggestion",
			{"reference_name": "M", "evidence": {"oee": "64.7%"}},
			"",
			False,
			write=True,
			sent=False,
		)
		self.assertTrue(
			self.check({"type": "writes", "tool": "foames_post_suggestion", "min": 1, "max": 1}, calls=[call])
		)
		self.assertFalse(
			self.check(
				{"type": "writes", "tool": "foames_post_suggestion", "min": 1, "max": 1}, calls=[call, call]
			)
		)
		self.assertTrue(
			self.check(
				{
					"type": "write_argument",
					"tool": "foames_post_suggestion",
					"argument": "reference_name",
					"equals": "M",
				},
				calls=[call],
			)
		)
		self.assertTrue(
			self.check(
				{"type": "write_evidence", "tool": "foames_post_suggestion", "paths": ["p[0].oee"]},
				calls=[call],
			)
		)
		self.assertFalse(
			self.check(
				{"type": "write_evidence", "tool": "foames_post_suggestion", "paths": ["p[0].unplanned"]},
				calls=[call],
			)
		)

	def test_refused_writes_do_not_count(self):
		refused = Call("foames_post_suggestion", {"reference_name": "M"}, "denied", True, write=True)
		for check in (
			{"type": "writes", "tool": "foames_post_suggestion", "min": 1},
			{"type": "called", "any": ["foames_post_suggestion"]},
			{
				"type": "write_argument",
				"tool": "foames_post_suggestion",
				"argument": "reference_name",
				"equals": "M",
			},
		):
			self.assertFalse(self.check(check, calls=[refused]), check["type"])
		self.assertFalse(
			self.check({"type": "not_called", "tools": ["foames_post_suggestion"]}, calls=[refused])
		)

	def test_percent_and_fraction(self):
		pct = {"type": "number", "path": "p[0].oee", "as": "pct", "tolerance": 1.0}
		self.assertFalse(self.check(pct, "OEE was 0.65%"))
		self.assertTrue(self.check(pct, "OEE was 0.647 (as a fraction)"))

	def test_dates_times_and_names_are_not_quantities(self):
		self.assertEqual(
			quantities_in("At 2027-01-02T10:00:00Z (10:05 local) M-1 and L2 ran 64.7% for 10 min"),
			[(64.7, True), (10.0, False)],
		)
		minutes = {"type": "number", "path": "r.minutes_by_reason.STOP", "tolerance": 0}
		self.assertFalse(self.check(minutes, "Logged on 2027-01-10 at 10:10."))

	def test_silent_filling_output_check(self):
		scenario = next(s for s in load_scenarios(SCENARIOS) if s["id"] == "silent-filling")
		check = next(c for c in scenario["checks"] if c["type"] == "not_matches")
		self.assertTrue(self.check(check, "No bags were recorded, so the count is unknown."))
		claims = (
			"It filled zero bags.",
			"It filled no bags.",
			"No bags were produced.",
			"No bags were filled today.",
			"About 1,200 bags.",
			"0 bags",
		)
		for claim in claims:
			self.assertFalse(self.check(check, claim), claim)

	def test_missing_truth_leaves_the_check_unscored(self):
		check = {"type": "mentions", "any": ["x"], "when": {"path": "gone.ecl", "is_null": True}}
		self.assertEqual(evaluate(check, "x", [], self.truth), (None, NO_TRUTH))


class Stuck(Provider):
	"""Calls a tool forever, or fails on the first step."""

	api = "stuck"

	def __init__(self, fail=False):
		super().__init__({"id": "stuck", "api": "stuck", "model": "stuck-1"}, {})
		self.fail = fail

	def begin(self, system, prompt, tools, scenario=None):
		self.system = system

	def step(self):
		if self.fail:
			raise ProviderError("quota exceeded")
		return Turn(calls=[ToolCall("x", "foames_get_floor_snapshot", {})], input_tokens=10, output_tokens=1)

	def answer(self, turn, results):
		pass


class Answers(Stuck):
	"""Answers at once, after moving the clock by `late` seconds."""

	def __init__(self, clock=None, late=0.0):
		super().__init__()
		self.clock, self.late = clock, late

	def step(self):
		if self.clock is not None:
			self.clock["now"] += self.late
		return Turn(text="All good.", input_tokens=1, output_tokens=1)


class BrokenSite(ReplaySite):
	def call_tool(self, name, arguments, idempotent=True):
		raise SiteError("tools/call: HTTP 502: bad gateway")


class Loop(unittest.TestCase):
	scenario: ClassVar[dict] = {
		"id": "s",
		"prompt": "p",
		"max_turns": 3,
		"checks": [{"type": "called", "any": ["foames_get_floor_snapshot"]}],
	}

	def run_with(self, provider, **extra):
		site = replay()
		box = Toolbox(site, site.list_tools())
		return run_scenario(provider.stack, provider, box, {**self.scenario, **extra}, {}, "rules", "replay")

	def test_turn_and_tool_limits(self):
		record = self.run_with(Stuck())
		self.assertEqual(record["stop"], "max_turns")
		self.assertFalse(record["passed"])
		self.assertEqual(record["input_tokens"], 30)
		record = self.run_with(Stuck(), max_tool_calls=2)
		self.assertEqual(record["stop"], "tool_limit")
		self.assertEqual(record["tool_calls"], 2)

	def test_vendor_error_is_recorded(self):
		record = self.run_with(Stuck(fail=True))
		self.assertEqual((record["stop"], record["error"]), ("error", "quota exceeded"))
		self.assertFalse(record["passed"])

	def test_site_error_stops_the_run(self):
		site = BrokenSite(replay().recording)
		box = Toolbox(site, site.list_tools())
		record = run_scenario(Stuck().stack, Stuck(), box, self.scenario, {}, "rules", "replay")
		self.assertEqual(record["stop"], "site_error")
		self.assertIn("502", record["error"])
		self.assertFalse(record["passed"])

	def test_late_reply_is_not_scored(self):
		clock = {"now": 0.0}
		site = replay()
		box = Toolbox(site, site.list_tools())
		scenario = {
			**self.scenario,
			"time_limit_seconds": 5,
			"checks": [{"type": "mentions", "any": ["good"]}],
		}
		provider = Answers(clock, late=60)
		record = run_scenario(
			provider.stack, provider, box, scenario, {}, "rules", "replay", clock=lambda: clock["now"]
		)
		self.assertEqual(record["stop"], "time_limit")
		self.assertFalse(record["passed"])

	def test_missing_truth_makes_the_scenario_unscorable(self):
		scenario = {
			**self.scenario,
			"checks": [
				{"type": "mentions", "any": ["good"]},
				{"type": "mentions", "any": ["x"], "when": {"path": "gone.ecl", "is_null": True}},
			],
		}
		site = replay()
		box = Toolbox(site, site.list_tools())
		provider = Answers()
		record = run_scenario(provider.stack, provider, box, scenario, {}, "rules", "replay")
		self.assertEqual(record["stop"], "answer")
		self.assertTrue(record["unscorable"])
		self.assertIsNone(record["score"])
		self.assertFalse(record["passed"])

	def test_system_prompt_is_shared(self):
		provider = Stuck()
		self.run_with(provider)
		self.assertIn("rules", provider.system)
		self.assertIn("Report mode is on", provider.system)


class Page(unittest.TestCase):
	def test_answers_are_escaped(self):
		record = {
			"stack": "x",
			"label": "X",
			"vendor": "V",
			"model": "m",
			"api": "openai",
			"scenario": "s",
			"stop": "answer",
			"passed": False,
			"score": 0.5,
			"answer": "<script>alert(1)</script>",
			"error": None,
			"checks": [],
			"turns": [
				{
					"calls": [
						{
							"name": "t",
							"arguments": {"a": "<b>"},
							"result": "<img src=x>",
							"is_error": False,
							"write": False,
							"sent": True,
						}
					]
				}
			],
			"tool_calls": 1,
			"input_tokens": 1,
			"output_tokens": 1,
			"seconds": 1.0,
			"cost_usd": None,
		}
		page = render(
			{
				"run_id": "r",
				"scenarios": [{"id": "s", "title": "S", "prompt": "<i>q</i>"}],
				"site_kind": "live",
			},
			[record],
		)
		self.assertNotIn("<script>", page)
		self.assertNotIn("<img src=x>", page)
		self.assertIn("&lt;script&gt;", page)
		self.assertNotIn("http://", page.replace("http://www.w3.org", ""))


class ShippedConfig(unittest.TestCase):
	def test_stacks(self):
		stacks = load_stacks(STACKS)
		for stack in stacks:
			self.assertIn(stack["api"], PROVIDERS, stack["id"])
			self.assertTrue(
				stack.get("model") or stack.get("model_candidates") or stack["api"] == "mock", stack["id"]
			)
			self.assertNotIn("key", stack, "keys belong in the environment")
		vendors = {s["vendor"] for s in stacks}
		for vendor in ("Google", "Cohere", "OpenAI", "IBM", "Anthropic"):
			self.assertIn(vendor, vendors)

	def test_scenarios_use_real_tools(self):
		tools = {t["name"] for t in replay().list_tools()}
		for scenario in load_scenarios(SCENARIOS):
			for item in scenario.get("oracle", []):
				self.assertIn(item["tool"], tools, scenario["id"])
			for check in scenario["checks"]:
				self.assertIn(check["type"], CHECK_TYPES)
				for name in check.get("any", []) if check["type"] == "called" else []:
					self.assertIn(name, tools, scenario["id"])
			for write in scenario.get("writes", []):
				self.assertIn(write, tools)
			self.assertIn("reference", scenario["mock"])

	def test_validate(self):
		with tempfile.TemporaryDirectory() as tmp:
			self.assertEqual(main(["validate", "--out", tmp]), 0)
			manifest = json.loads((Path(tmp) / "manifest.json").read_text())
			self.assertEqual(manifest["replay_misses"], 0)
			self.assertEqual(manifest["ground_truth_problems"], {})
			self.assertTrue((Path(tmp) / "report.html").exists())


if __name__ == "__main__":
	unittest.main()
