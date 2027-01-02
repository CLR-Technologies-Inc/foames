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

"""The visitor service: modes, fallbacks, limits and the HTTP surface, on the bundled fixture."""

from __future__ import annotations

import json
import threading
import time
import unittest
import urllib.error
import urllib.request

from foames_agent_stacks.cli import FIXTURE, SCENARIOS
from foames_agent_stacks.free import Budget
from foames_agent_stacks.http import Client
from foames_agent_stacks.scenarios import load_scenarios
from foames_agent_stacks.serve import Service, make_handler
from foames_agent_stacks.site import ReplaySite

from tests.fake_server import FakeServer

REFERENCE = {"id": "ref", "host": "FoaMES (no model)", "api": "mock", "plan": "local", "script": "reference"}


def chat(text: str) -> dict:
	return {
		"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
		"usage": {"prompt_tokens": 10, "completion_tokens": 5},
	}


def openai_source(sid: str, base: str, **extra) -> dict:
	return {
		"id": sid,
		"host": f"Host {sid}",
		"api": "openai",
		"plan": "free",
		"key_env": "K",
		"base_url": base,
		"model": "open/model-1",
		"max_tokens_field": "max_tokens",
		"open_weights": True,
		**extra,
	}


def make_service(columns, recorded=None, limits=None, env=None) -> Service:
	config = {
		"limits": {
			"workers": 1,
			"queue": 10,
			"visitor_runs_per_hour": 50,
			"visitor_runs_per_day": 50,
			**(limits or {}),
		},
		"columns": columns,
	}
	service = Service(
		config,
		load_scenarios(SCENARIOS),
		lambda: ReplaySite.load(FIXTURE),
		env or {"K": "key"},
		Budget({}),
		recorded=recorded,
	)
	service.catalog.client_factory = lambda s: Client(timeout=10, retries=0)
	return service


def finish(service: Service, status_payload, timeout=20.0) -> dict:
	status, payload = status_payload
	assert status == 202, payload
	deadline = time.time() + timeout
	while time.time() < deadline:
		view = service.view(payload["id"])
		if view["finished"]:
			return view
		time.sleep(0.05)
	raise AssertionError("the run did not finish")


class Modes(unittest.TestCase):
	def test_reference_column_runs_live_on_the_site(self):
		service = make_service([{"id": "reference", "label": "Ref", "free": [REFERENCE], "simulated": []}])
		service.start()
		view = finish(
			service, service.submit("v", "US", {"scenario": "packaging-oee", "columns": ["reference"]})
		)
		record = view["items"][0]["record"]
		self.assertEqual(record["mode"], "reference")
		self.assertTrue(record["passed"])
		self.assertEqual(record["calls"][0]["name"], "foames_list_oee_periods")
		self.assertNotIn("oracle", json.dumps(service.catalog_view("US")["scenarios"]))

	def test_free_run_names_model_and_host_and_draws_on_the_allowance(self):
		with FakeServer({("POST", "/v1/chat/completions"): [chat("The OEE is 64.7%.")]}) as host:
			source = openai_source("groq", host.url + "/v1", daily_requests=5)
			service = make_service([{"id": "openai", "vendor": "OpenAI", "free": [source], "simulated": []}])
			service.start()
			view = finish(
				service, service.submit("v", "US", {"scenario": "packaging-oee", "columns": ["openai"]})
			)
			record = view["items"][0]["record"]
			self.assertEqual(
				(record["mode"], record["model"], record["host"]), ("free", "open/model-1", "Host groq")
			)
			self.assertTrue(record["open_weights"])
			self.assertEqual(service.budget.used(source)["requests"], 1)
			self.assertEqual(host.requests[0]["headers"]["Authorization"], "Bearer key")
			# the same question again within the cache window costs nothing
			again = finish(
				service, service.submit("w", "US", {"scenario": "packaging-oee", "columns": ["openai"]})
			)
			self.assertIn("cached_seconds", again["items"][0]["record"])
			self.assertEqual(len(host.requests), 1)

	def test_refused_host_falls_through_to_the_next_source(self):
		routes = {
			("POST", "/a/chat/completions"): [(429, {"error": "quota"}, {"Retry-After": "1"})],
			("POST", "/b/chat/completions"): [chat("done")],
		}
		with FakeServer(routes) as host:
			first = openai_source("a", host.url + "/a")
			second = openai_source("b", host.url + "/b")
			service = make_service([{"id": "c", "free": [first, second], "simulated": []}])
			service.start()
			view = finish(service, service.submit("v", "US", {"scenario": "floor-status", "columns": ["c"]}))
			item = view["items"][0]
			self.assertEqual(item["record"]["host"], "Host b")
			self.assertEqual(item["tried"][0]["host"], "Host a")
			self.assertIn("quota", item["tried"][0]["reason"])
			self.assertFalse(service.catalog.candidates("c", "US")[1][0]["ready"], "the refused source rests")

	def test_auto_falls_back_to_the_recorded_run(self):
		recorded = {
			("anthropic-claude", "packaging-oee"): {
				"stack": "anthropic-claude",
				"scenario": "packaging-oee",
				"model": "claude-x",
				"answer": "OEE is 64.7%, availability 82.4%, performance 79.1%, quality 99.3%.",
				"stop": "answer",
				"started_at": "2027-01-02T00:00:00+00:00",
				"turns": [{"calls": [{"name": "foames_list_oee_periods", "arguments": {}, "result": "{}"}]}],
			}
		}
		column = {"id": "anthropic", "vendor": "Anthropic", "free": [], "simulated": ["anthropic-claude"]}
		service = make_service([column], recorded=recorded)
		service.start()
		view = finish(
			service, service.submit("v", "US", {"scenario": "packaging-oee", "columns": ["anthropic"]})
		)
		record = view["items"][0]["record"]
		self.assertEqual(record["mode"], "simulated")
		self.assertEqual(record["model"], "claude-x")
		self.assertIn("checked again", record["notes"])
		free_only = finish(
			service,
			service.submit(
				"v", "US", {"scenario": "packaging-oee", "columns": ["anthropic"], "mode": "free"}
			),
		)
		self.assertEqual(free_only["items"][0]["state"], "unavailable")
		none_yet = finish(
			service, service.submit("v", "US", {"scenario": "floor-status", "columns": ["anthropic"]})
		)
		self.assertIn("no recorded run", none_yet["items"][0]["message"])

	def test_newest_recording_wins(self):
		def recording(model, day):
			return {
				"model": model,
				"answer": "OEE is 64.7%.",
				"stop": "answer",
				"started_at": f"2027-01-0{day}T00:00:00+00:00",
				"turns": [],
			}

		recorded = {
			("old-stack", "packaging-oee"): recording("old-model", 1),
			("new-stack", "packaging-oee"): recording("new-model", 2),
		}
		column = {"id": "v", "free": [], "simulated": ["old-stack", "new-stack"]}
		service = make_service([column], recorded=recorded)
		service.start()
		view = finish(service, service.submit("v", "US", {"scenario": "packaging-oee", "columns": ["v"]}))
		self.assertEqual(view["items"][0]["record"]["model"], "new-model")

	def test_auto_replays_the_last_free_answer_and_says_so(self):
		with FakeServer({("POST", "/v1/chat/completions"): [chat("The OEE is 64.7%.")]}) as host:
			source = openai_source("one", host.url + "/v1", daily_requests=1)
			column = {"id": "c", "free": [source], "simulated": []}
			service = make_service([column], limits={"cache_minutes": 0})
			service.start()
			ask = {"scenario": "packaging-oee", "columns": ["c"]}
			first = finish(service, service.submit("v", "US", ask))
			self.assertEqual(first["items"][0]["record"]["mode"], "free")
			again = finish(service, service.submit("v", "US", ask))
			self.assertEqual(again["items"][0]["record"]["mode"], "free-replay")
			self.assertIn("free run", again["items"][0]["record"]["notes"])
			service.limits["cache_minutes"] = 10
			finish(service, service.submit("v", "US", ask))
			simulated = finish(service, service.submit("v", "US", {**ask, "mode": "simulated"}))
			self.assertEqual(
				simulated["items"][0]["state"], "unavailable", "Simulated never serves a free replay"
			)
			self.assertEqual(len(host.requests), 1)

	def test_unfinished_free_runs_are_not_cached(self):
		call = {
			"choices": [
				{
					"message": {
						"role": "assistant",
						"content": None,
						"tool_calls": [
							{
								"id": "t1",
								"type": "function",
								"function": {"name": "foames_list_oee_periods", "arguments": "{}"},
							}
						],
					},
					"finish_reason": "tool_calls",
				}
			],
			"usage": {"prompt_tokens": 10, "completion_tokens": 5},
		}
		with FakeServer({("POST", "/v1/chat/completions"): [call]}) as host:
			source = openai_source("loop", host.url + "/v1")
			service = make_service([{"id": "c", "free": [source], "simulated": []}], limits={"max_turns": 1})
			service.start()
			ask = {"scenario": "packaging-oee", "columns": ["c"], "mode": "free"}
			first = finish(service, service.submit("v", "US", ask))
			self.assertNotEqual(first["items"][0]["record"]["stop"], "answer")
			again = finish(service, service.submit("w", "US", ask))
			self.assertNotIn("cached_seconds", again["items"][0]["record"])
			self.assertEqual(len(host.requests), 2)

	def test_free_cache_is_kept_per_region_rule(self):
		source = openai_source("gem", "https://h/v1", not_for_regions=["EEA"])
		service = make_service([{"id": "g", "free": [source], "simulated": []}])
		self.assertNotEqual(
			service._cache_key("g", "packaging-oee", "free", "US"),
			service._cache_key("g", "packaging-oee", "free", "DE"),
		)
		self.assertEqual(
			service._cache_key("g", "packaging-oee", "simulated", "US"),
			service._cache_key("g", "packaging-oee", "simulated", "DE"),
		)

	def test_region_rule_skips_a_source(self):
		with FakeServer({("POST", "/v1/chat/completions"): [chat("ok")]}) as host:
			source = openai_source("gem", host.url + "/v1", not_for_regions=["EEA"])
			service = make_service([{"id": "g", "free": [source], "simulated": []}])
			self.assertFalse(service.catalog_view("DE")["columns"][0]["free"]["ready"])
			self.assertTrue(service.catalog_view("US")["columns"][0]["free"]["ready"])


class Limits(unittest.TestCase):
	def test_input_is_checked_and_visitors_are_capped(self):
		service = make_service(
			[{"id": "reference", "free": [REFERENCE], "simulated": []}],
			limits={"visitor_runs_per_hour": 1, "columns_per_run": 1},
		)
		self.assertEqual(service.submit("v", None, {"scenario": "nope", "columns": ["reference"]})[0], 400)
		self.assertEqual(service.submit("v", None, {"scenario": "floor-status", "columns": ["x"]})[0], 400)
		self.assertEqual(
			service.submit("v", None, {"scenario": "floor-status", "columns": ["reference"], "mode": "paid"})[
				0
			],
			400,
		)
		self.assertEqual(service.submit("v", None, ["not", "an", "object"])[0], 400)
		service.start()
		finish(service, service.submit("v", None, {"scenario": "floor-status", "columns": ["reference"]}))
		status, payload = service.submit("v", None, {"scenario": "floor-status", "columns": ["reference"]})
		self.assertEqual(status, 429)
		self.assertIn("this hour", payload["error"])


class Http(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		from http.server import ThreadingHTTPServer

		cls.service = make_service([{"id": "reference", "free": [REFERENCE], "simulated": []}])
		cls.service.start()
		cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cls.service, frozenset({"127.0.0.1"})))
		cls.url = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
		threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

	@classmethod
	def tearDownClass(cls):
		cls.httpd.shutdown()
		cls.httpd.server_close()

	def request(self, path, body=None, headers=None):
		data = json.dumps(body).encode() if body is not None else None
		req = urllib.request.Request(self.url + path, data=data, headers=headers or {})
		try:
			with urllib.request.urlopen(req, timeout=10) as r:
				return r.status, dict(r.headers), r.read()
		except urllib.error.HTTPError as e:
			return e.code, dict(e.headers), e.read()

	def test_page_and_headers(self):
		status, headers, body = self.request("/")
		self.assertEqual(status, 200)
		self.assertIn(b"One question, every AI vendor", body)
		self.assertIn("script-src 'self'", headers["Content-Security-Policy"])
		self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
		self.assertEqual(self.request("/static/app.js")[0], 200)
		status, _, body = self.request("/api/catalog")
		self.assertEqual(json.loads(body)["columns"][0]["id"], "reference")
		self.assertEqual(self.request("/api/runs/../../etc")[0], 404)

	def test_posts_are_checked(self):
		good = {"scenario": "floor-status", "columns": ["reference"]}
		json_type = {"Content-Type": "application/json"}
		self.assertEqual(self.request("/api/runs", good, {"Content-Type": "text/plain"})[0], 415)
		cross = {**json_type, "Origin": "https://elsewhere.example"}
		self.assertEqual(self.request("/api/runs", good, cross)[0], 403)
		status, _, body = self.request("/api/runs", good, {**json_type, "CF-Connecting-IP": "203.0.113.7"})
		self.assertEqual(status, 202)
		run = self.service.runs[json.loads(body)["id"]]
		self.assertEqual(
			run.visitor, "203.0.113.7", "the tunnel's client address is used behind a trusted proxy"
		)
		status, _, body = self.request("/api/runs/" + run.id)
		self.assertEqual(status, 200)


if __name__ == "__main__":
	unittest.main()
