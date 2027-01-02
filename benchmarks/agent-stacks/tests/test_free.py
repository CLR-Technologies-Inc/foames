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

"""Free sources: plans, regions, allowances, model choice and the recorded runs."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from foames_agent_stacks.cli import FREE, SCENARIOS, load_stacks
from foames_agent_stacks.free import (
	AllowanceUsed,
	Budget,
	BudgetedProvider,
	FreeCatalog,
	VisitorLimits,
	blocked_for,
	expand,
	load_free,
)
from foames_agent_stacks.http import Client, HttpError
from foames_agent_stacks.providers import Provider, Turn
from foames_agent_stacks.recorded import load_recorded, rescore
from foames_agent_stacks.scenarios import load_scenarios

from tests.fake_server import FakeServer

DAY = 86400.0


class Clock:
	def __init__(self, now: float = 1_800_000_000.0):
		self.now = now

	def __call__(self) -> float:
		return self.now


def openrouter_like(base: str, models: list[dict]) -> dict:
	return {
		"id": "or",
		"host": "OpenRouter free models",
		"api": "openai",
		"plan": "free",
		"key_env": "OR_KEY",
		"guard": "zero-price",
		"base_url": base,
		"require_free": True,
		"require_tools": True,
		"model_candidates": ["vendor/*:free"],
	}


def config_with(*sources: dict) -> dict:
	return {"columns": [{"id": "col", "vendor": "V", "free": list(sources), "simulated": []}]}


class Regions(unittest.TestCase):
	def test_region_rules(self):
		source = {"not_for_regions": ["EEA", "CH", "GB"]}
		self.assertTrue(blocked_for(source, "DE"))
		self.assertTrue(blocked_for(source, "no"))
		self.assertTrue(blocked_for(source, "GB"))
		self.assertTrue(blocked_for(source, None), "an unknown country is kept out")
		self.assertTrue(blocked_for(source, "XX"))
		self.assertFalse(blocked_for(source, "US"))
		self.assertFalse(blocked_for({}, None))

	def test_placeholders_and_keys(self):
		source = {"key_env": "K", "base_url": "https://h/accounts/{ACCOUNT}/v1"}
		self.assertEqual(expand(source, {})[1], "no K on the server")
		self.assertEqual(expand(source, {"K": "x"})[1], "no ACCOUNT on the server")
		filled, _ = expand(source, {"K": "x", "ACCOUNT": "abc"})
		self.assertEqual(filled["base_url"], "https://h/accounts/abc/v1")

	def test_project_id_is_needed_too(self):
		source = {"key_env": "K", "project_id_env": "P"}
		self.assertEqual(expand(source, {"K": "x"})[1], "no P on the server")
		self.assertIsNotNone(expand(source, {"K": "x", "P": "p"})[0])


class Allowances(unittest.TestCase):
	def test_daily_group_and_minute_caps(self):
		clock = Clock()
		budget = Budget({"g": {"daily_requests": 3}}, clock=clock)
		a = {"id": "a", "budget_group": "g", "daily_requests": 2, "rpm": 10}
		b = {"id": "b", "budget_group": "g"}
		self.assertTrue(budget.spend_request(a)[0])
		self.assertTrue(budget.spend_request(a)[0])
		self.assertEqual(budget.spend_request(a), (False, "today's free allowance is used up"))
		self.assertTrue(budget.spend_request(b)[0])
		self.assertFalse(budget.spend_request(b)[0], "the group's allowance is shared")
		clock.now += DAY
		self.assertTrue(budget.spend_request(a)[0], "a new UTC day starts a new allowance")
		fast = {"id": "f", "rpm": 1}
		self.assertTrue(budget.spend_request(fast)[0])
		self.assertEqual(budget.spend_request(fast), (False, "busy this minute"))
		clock.now += 61
		self.assertTrue(budget.spend_request(fast)[0])

	def test_tokens_and_persistence(self):
		clock = Clock()
		with tempfile.TemporaryDirectory() as tmp:
			path = Path(tmp) / "state" / "allowances.json"
			source = {"id": "w", "daily_tokens": 100}
			first = Budget({}, path, clock=clock)
			first.spend_request(source)
			first.spend_tokens(source, 150)
			again = Budget({}, path, clock=clock)
			self.assertEqual(again.room(source), (False, "today's free token allowance is used up"))
			clock.now += DAY
			self.assertTrue(Budget({}, path, clock=clock).room(source)[0], "yesterday's count is dropped")

	def test_visitor_limits(self):
		clock = Clock()
		limits = VisitorLimits(per_hour=2, per_day=3, clock=clock)
		self.assertTrue(limits.admit("v")[0])
		self.assertIn("still running", limits.admit("v")[1])
		limits.done("v")
		self.assertTrue(limits.admit("v")[0])
		limits.done("v")
		self.assertIn("this hour", limits.admit("v")[1])
		self.assertTrue(limits.admit("other")[0], "each visitor has their own count")
		clock.now += 3601
		self.assertTrue(limits.admit("v")[0])
		limits.done("v")
		self.assertIn("today", limits.admit("v")[1])


class Catalog(unittest.TestCase):
	def test_zero_price_guard_picks_only_free_models(self):
		models = {
			"data": [
				{
					"id": "vendor/big:free",
					"pricing": {"prompt": "0", "completion": "0"},
					"supported_parameters": ["tools"],
				},
				{"id": "vendor/paid:free", "pricing": {"prompt": "0.000001", "completion": "0"}},
				{
					"id": "vendor/notools:free",
					"pricing": {"prompt": "0", "completion": "0"},
					"supported_parameters": [],
				},
				{"id": "vendor/zz-paid", "pricing": {"prompt": "0.1", "completion": "0.1"}},
			]
		}
		with FakeServer({("GET", "/v1/models"): [models]}) as server:
			source = openrouter_like(server.url + "/v1", [])
			catalog = FreeCatalog(config_with(source), {"OR_KEY": "k"}, Budget({}))
			ready, _ = catalog.candidates("col", "US")
			self.assertEqual([s["model"] for s in ready], ["vendor/big:free"])
			self.assertEqual(server.requests[0]["headers"]["Authorization"], "Bearer k")

	def test_no_listing_means_no_free_model(self):
		with FakeServer({("GET", "/v1/models"): [(500, {"error": "down"}, {})]}) as server:
			source = openrouter_like(server.url + "/v1", [])
			catalog = FreeCatalog(
				config_with(source),
				{"OR_KEY": "k"},
				Budget({}),
				client_factory=lambda s: Client(retries=0),
			)
			ready, seen = catalog.candidates("col", "US")
			self.assertEqual(ready, [])
			self.assertIn("could not list models", seen[0]["reason"])

	def test_trial_plans_need_permission(self):
		source = {"id": "t", "host": "T", "api": "mock", "plan": "trial", "script": "reference"}
		self.assertEqual(FreeCatalog(config_with(source), {}, Budget({})).candidates("col", "US")[0], [])
		ready, _ = FreeCatalog(config_with(source), {}, Budget({}), allow_trial=True).candidates("col", "US")
		self.assertEqual(len(ready), 1)
		paid = {"id": "p", "host": "P", "api": "mock", "plan": "paid", "script": "reference"}
		self.assertIn(
			"not free", FreeCatalog(config_with(paid), {}, Budget({})).candidates("col", "US")[1][0]["reason"]
		)

	def test_refused_source_cools_down(self):
		clock = Clock()
		source = {"id": "m", "host": "M", "api": "mock", "plan": "local", "script": "reference"}
		catalog = FreeCatalog(config_with(source), {}, Budget({}), clock=clock)
		why = catalog.cool(source, HttpError("https://h", 429, "slow down", retry_after=5))
		self.assertEqual(catalog.candidates("col", "US")[0], [])
		self.assertEqual(catalog.candidates("col", "US")[1][0]["reason"], why)
		clock.now += 901
		self.assertEqual(len(catalog.candidates("col", "US")[0]), 1)
		self.assertEqual(catalog.cool(source, AllowanceUsed("used up")), "used up")
		self.assertEqual(len(catalog.candidates("col", "US")[0]), 1, "an allowance stop is no host refusal")

	def test_budgeted_provider_stops_before_sending(self):
		class Counting(Provider):
			sent = 0

			def step(self):
				Counting.sent += 1
				return Turn(text="ok", input_tokens=3, output_tokens=4)

		source = {"id": "c", "daily_requests": 1, "daily_tokens": 100}
		budget = Budget({})
		provider = BudgetedProvider(Counting({"id": "c", "api": "x"}, {}), source, budget)
		provider.step()
		with self.assertRaises(AllowanceUsed):
			provider.step()
		self.assertEqual(Counting.sent, 1)
		self.assertEqual(budget.state["tokens"]["c"], 7)


class Shipped(unittest.TestCase):
	def test_free_config(self):
		config = load_free(FREE)
		stacks = {s["id"] for s in load_stacks()}
		for column in config["columns"]:
			for stack_id in column.get("simulated") or []:
				self.assertIn(stack_id, stacks, f"{column['id']} simulates an unknown stack")
			for source in column.get("free") or []:
				self.assertIn(source.get("plan"), ("free", "local", "trial"), source["id"])
				self.assertIn("host", source, source["id"])
				if urlsplit(source.get("base_url", "")).hostname == "openrouter.ai":
					self.assertEqual(source.get("guard"), "zero-price", source["id"])
					self.assertTrue(all(c.endswith(":free") for c in source["model_candidates"]))
			if not column.get("free"):
				self.assertTrue(column.get("why_no_free"), column["id"])
		cohere = next(c for c in config["columns"] if c["id"] == "cohere")
		self.assertEqual(cohere["free"], [])
		hosts = {urlsplit(s.get("base_url", "")).hostname for c in config["columns"] for s in c["free"]}
		self.assertFalse(hosts & {"api.cerebras.ai", "integrate.api.nvidia.com", "api.cohere.com"})
		gemini = next(s for c in config["columns"] for s in c["free"] if s["id"] == "gemini-free")
		self.assertEqual(gemini["not_for_regions"], ["EEA", "CH", "GB"])


class Recorded(unittest.TestCase):
	def test_newest_answer_wins_and_is_checked_again(self):
		full = next(s for s in load_scenarios(SCENARIOS) if s["id"] == "packaging-oee")
		scenario = {
			**full,
			"checks": [c for c in full["checks"] if c.get("path") in (None, "periods[0].oee")],
		}
		base = {
			"stack": "openai-gpt",
			"scenario": "packaging-oee",
			"api": "openai",
			"site": "live",
			"stop": "answer",
			"model": "gpt-x",
			"turns": [{"calls": [{"name": "foames_list_oee_periods", "arguments": {}, "result": "{}"}]}],
		}
		lines = [
			{**base, "started_at": "2027-01-01T00:00:00+00:00", "answer": "OEE 10%"},
			{**base, "started_at": "2027-01-03T00:00:00+00:00", "answer": "OEE 64.7%"},
			{**base, "started_at": "2027-01-05T00:00:00+00:00", "answer": "x", "stop": "error"},
			{**base, "started_at": "2027-01-06T00:00:00+00:00", "answer": "x", "api": "mock"},
		]
		with tempfile.TemporaryDirectory() as tmp:
			(Path(tmp) / "run.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json\n")
			recorded = load_recorded(Path(tmp), Path(tmp) / "missing")
		record = recorded[("openai-gpt", "packaging-oee")]
		self.assertEqual(record["answer"], "OEE 64.7%")
		truth = {"periods": [{"oee": 0.647}]}
		self.assertTrue(rescore(record, scenario, truth)["passed"])
		self.assertFalse(rescore(record, scenario, {"periods": [{"oee": 0.2}]})["passed"])
		missing = rescore(record, scenario, {})
		self.assertTrue(missing["unscorable"])
		self.assertFalse(missing["passed"], "a replay with no ground truth is never shown as correct")
		self.assertIsNone(missing["score"])


if __name__ == "__main__":
	unittest.main()
