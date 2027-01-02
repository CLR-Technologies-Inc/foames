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

"""Each vendor adapter against a local stand-in for its API: the request it sends, how it reads the
answer, and what it sends back with the tool results."""

from __future__ import annotations

import unittest

from foames_agent_stacks.cli import missing_env
from foames_agent_stacks.http import Client
from foames_agent_stacks.providers import (
	MissingCredential,
	basic_schema,
	make_provider,
	pick_model,
)

from tests.fake_server import FakeServer

TOOLS = [
	{
		"name": "foames_get_machine",
		"description": "One machine",
		"parameters": {
			"type": "object",
			"properties": {"machine": {"type": "string", "minimum": 1}},
			"required": ["machine"],
			"additionalProperties": False,
		},
	}
]
ENV = {"KEY": "secret-key", "PROJECT": "proj-1"}


def header(request, name):
	return {k.lower(): v for k, v in request["headers"].items()}.get(name)


def client():
	return Client(timeout=5, retries=0)


def two_turns(provider):
	provider.begin("system rules", "How is M-1?", TOOLS)
	first = provider.step()
	provider.answer(first, [(first.calls[0], '{"status": "Running"}', False)])
	second = provider.step()
	return first, second


class ModelChoice(unittest.TestCase):
	def test_first_matching_pattern_newest_match(self):
		available = ["gemini-3.5-flash", "gemini-3.8-flash", "gemini-3.8-flash-lite", "gemini-3.8-pro"]
		self.assertEqual(pick_model(available, ["gemini-4*-flash", "gemini-3*-flash"]), "gemini-3.8-flash")
		self.assertEqual(pick_model(available, ["gemini-3*-flash*"], exclude=["*lite*"]), "gemini-3.8-flash")
		self.assertIsNone(pick_model(available, ["claude-*"]))

	def test_natural_order(self):
		self.assertEqual(pick_model(["gpt-5.10", "gpt-5.9"], ["gpt-5*"]), "gpt-5.10")

	def test_basic_schema_drops_strict_keywords(self):
		schema = basic_schema(TOOLS[0]["parameters"])
		self.assertNotIn("additionalProperties", schema)
		self.assertNotIn("minimum", schema["properties"]["machine"])
		self.assertEqual(schema["required"], ["machine"])

	def test_basic_schema_keeps_property_names(self):
		schema = {
			"type": "object",
			"title": "Suggestion",
			"properties": {"title": {"type": "string", "title": "Title"}, "body": {"type": "string"}},
			"required": ["title"],
		}
		self.assertEqual(
			basic_schema(schema),
			{
				"type": "object",
				"properties": {"title": {"type": "string"}, "body": {"type": "string"}},
				"required": ["title"],
			},
		)

	def test_missing_env_names_every_variable(self):
		stack = {"id": "w", "api": "watsonx", "key_env": "WX_KEY", "project_id_env": "WX_PROJECT"}
		self.assertEqual(missing_env(stack, {"WX_KEY": "k"}), ["WX_PROJECT"])
		self.assertEqual(missing_env(stack, {"WX_KEY": "k", "WX_PROJECT": "p"}), [])
		self.assertEqual(missing_env({"id": "m", "api": "mock"}, {}), [])

	def test_missing_key(self):
		provider = make_provider({"id": "x", "api": "cohere", "key_env": "NOPE", "model": "m"}, {}, client())
		with self.assertRaises(MissingCredential):
			provider.headers()


class OpenAI(unittest.TestCase):
	def test_tool_round_trip(self):
		routes = {
			("POST", "/v1/chat/completions"): [
				{
					"choices": [
						{
							"message": {
								"role": "assistant",
								"content": None,
								"tool_calls": [
									{
										"id": "call_1",
										"type": "function",
										"function": {
											"name": "foames_get_machine",
											"arguments": '{"machine": "M-1"}',
										},
									}
								],
							},
							"finish_reason": "tool_calls",
						}
					],
					"usage": {"prompt_tokens": 100, "completion_tokens": 10},
				},
				{
					"choices": [
						{
							"message": {"role": "assistant", "content": "M-1 is running."},
							"finish_reason": "stop",
						}
					],
					"usage": {"prompt_tokens": 120, "completion_tokens": 8},
				},
			],
			("GET", "/v1/models"): [{"data": [{"id": "gpt-5.5"}, {"id": "gpt-6.1"}, {"id": "gpt-6.1-mini"}]}],
		}
		with FakeServer(routes) as server:
			stack = {
				"id": "o",
				"api": "openai",
				"key_env": "KEY",
				"base_url": server.url + "/v1",
				"model_candidates": ["gpt-6*"],
				"model_exclude": ["*mini*"],
			}
			provider = make_provider(stack, ENV, client())
			self.assertEqual(provider.resolve_model(), "gpt-6.1")
			first, second = two_turns(provider)
			self.assertEqual(first.calls[0].arguments, {"machine": "M-1"})
			self.assertEqual((first.input_tokens, first.output_tokens), (100, 10))
			self.assertEqual(second.text, "M-1 is running.")
			self.assertEqual(second.calls, [])
			sent = server.bodies("/v1/chat/completions")
			self.assertEqual(sent[0]["model"], "gpt-6.1")
			self.assertEqual(sent[0]["tools"][0]["function"]["name"], "foames_get_machine")
			self.assertIn("max_completion_tokens", sent[0])
			self.assertEqual(
				sent[1]["messages"][-1],
				{"role": "tool", "tool_call_id": "call_1", "content": '{"status": "Running"}'},
			)
			self.assertEqual(sent[1]["messages"][-2]["tool_calls"][0]["id"], "call_1")
			auth = [r["headers"].get("Authorization") for r in server.requests]
			self.assertTrue(all(a == "Bearer secret-key" for a in auth))

	def test_bad_arguments_are_reported_not_raised(self):
		routes = {
			("POST", "/v1/chat/completions"): [
				{
					"choices": [
						{
							"message": {
								"content": "",
								"tool_calls": [
									{
										"id": "c",
										"function": {"name": "foames_get_machine", "arguments": "{not json"},
									}
								],
							}
						}
					]
				}
			]
		}
		with FakeServer(routes) as server:
			provider = make_provider(
				{"id": "o", "api": "openai", "base_url": server.url + "/v1", "model": "m"}, {}, client()
			)
			provider.begin("s", "p", TOOLS)
			turn = provider.step()
			self.assertIsNone(turn.calls[0].arguments)
			self.assertEqual(turn.calls[0].raw_arguments, "{not json")
			self.assertNotIn("Authorization", server.requests[0]["headers"])


class Gemini(unittest.TestCase):
	def test_signatures_and_ids_travel_back(self):
		call_part = {
			"functionCall": {"name": "foames_get_machine", "args": {"machine": "M-1"}, "id": "fc-1"},
			"thoughtSignature": "sig-abc",
		}
		routes = {
			("POST", "/v1beta/models/gemini-3.8-flash:generateContent"): [
				{
					"candidates": [
						{
							"content": {
								"role": "model",
								"parts": [{"text": "thinking", "thought": True}, call_part],
							},
							"finishReason": "STOP",
						}
					],
					"usageMetadata": {
						"promptTokenCount": 50,
						"candidatesTokenCount": 5,
						"thoughtsTokenCount": 7,
					},
				},
				{
					"candidates": [
						{
							"content": {"role": "model", "parts": [{"text": "Running."}]},
							"finishReason": "STOP",
						}
					],
					"usageMetadata": {"promptTokenCount": 60, "candidatesTokenCount": 3},
				},
			],
			("GET", "/v1beta/models"): [
				{
					"models": [
						{
							"name": "models/gemini-3.8-flash",
							"supportedGenerationMethods": ["generateContent"],
						},
						{"name": "models/text-embedding-9", "supportedGenerationMethods": ["embedContent"]},
					]
				}
			],
		}
		with FakeServer(routes) as server:
			stack = {
				"id": "g",
				"api": "gemini",
				"key_env": "KEY",
				"base_url": server.url + "/v1beta",
				"model_candidates": ["gemini-*-flash"],
			}
			provider = make_provider(stack, ENV, client())
			self.assertEqual(provider.resolve_model(), "gemini-3.8-flash")
			first, second = two_turns(provider)
			self.assertEqual(first.text, "")
			self.assertEqual(first.output_tokens, 12)
			self.assertEqual(first.calls[0].id, "fc-1")
			self.assertEqual(second.text, "Running.")
			sent = server.bodies("/v1beta/models/gemini-3.8-flash:generateContent")
			declaration = sent[0]["tools"][0]["functionDeclarations"][0]
			self.assertIn("parametersJsonSchema", declaration)
			self.assertEqual(sent[0]["systemInstruction"]["parts"][0]["text"], "system rules")
			self.assertIn(call_part, sent[1]["contents"][1]["parts"])
			response = sent[1]["contents"][2]["parts"][0]["functionResponse"]
			self.assertEqual(
				response,
				{"name": "foames_get_machine", "id": "fc-1", "response": {"result": {"status": "Running"}}},
			)
			self.assertEqual(header(server.requests[0], "x-goog-api-key"), "secret-key")


class Cohere(unittest.TestCase):
	def test_tool_plan_round_trip(self):
		routes = {
			("POST", "/v2/chat"): [
				{
					"message": {
						"role": "assistant",
						"tool_plan": "I will read M-1.",
						"tool_calls": [
							{
								"id": "t1",
								"type": "function",
								"function": {"name": "foames_get_machine", "arguments": '{"machine":"M-1"}'},
							}
						],
					},
					"finish_reason": "TOOL_CALL",
					"usage": {"tokens": {"input_tokens": 70, "output_tokens": 9}},
				},
				{
					"message": {"role": "assistant", "content": [{"type": "text", "text": "M-1 runs."}]},
					"finish_reason": "COMPLETE",
					"usage": {"billed_units": {"input_tokens": 80, "output_tokens": 4}},
				},
			],
			("GET", "/v1/models"): [
				{"models": [{"name": "command-a-03-2025"}, {"name": "command-a-vision-07-2025"}]}
			],
		}
		with FakeServer(routes) as server:
			stack = {
				"id": "c",
				"api": "cohere",
				"key_env": "KEY",
				"base_url": server.url,
				"schema": "basic",
				"model_candidates": ["command-a-*"],
				"model_exclude": ["*vision*"],
			}
			provider = make_provider(stack, ENV, client())
			self.assertEqual(provider.resolve_model(), "command-a-03-2025")
			first, second = two_turns(provider)
			self.assertEqual(first.calls[0].arguments, {"machine": "M-1"})
			self.assertEqual(second.text, "M-1 runs.")
			self.assertEqual(second.input_tokens, 80)
			sent = server.bodies("/v2/chat")
			self.assertNotIn("additionalProperties", sent[0]["tools"][0]["function"]["parameters"])
			self.assertEqual(sent[1]["messages"][2]["tool_plan"], "I will read M-1.")
			self.assertEqual(
				sent[1]["messages"][3],
				{"role": "tool", "tool_call_id": "t1", "content": '{"status": "Running"}'},
			)


class Watsonx(unittest.TestCase):
	def test_iam_token_project_and_chat(self):
		routes = {
			("POST", "/identity/token"): [{"access_token": "iam-token", "expires_in": 3600}],
			("POST", "/ml/v1/text/chat"): [
				{
					"choices": [
						{
							"message": {
								"role": "assistant",
								"tool_calls": [
									{
										"id": "w1",
										"type": "function",
										"function": {
											"name": "foames_get_machine",
											"arguments": '{"machine":"M-1"}',
										},
									}
								],
							},
							"finish_reason": "tool_calls",
						}
					],
					"usage": {"prompt_tokens": 90, "completion_tokens": 12},
				},
				{
					"choices": [
						{"message": {"role": "assistant", "content": "Running."}, "finish_reason": "stop"}
					]
				},
			],
			("GET", "/ml/v1/foundation_model_specs"): [
				{
					"resources": [
						{"model_id": "ibm/granite-3-3-8b-instruct"},
						{"model_id": "ibm/granite-4-h-small"},
						{"model_id": "ibm/granite-guardian-3-8b"},
					]
				}
			],
		}
		with FakeServer(routes) as server:
			stack = {
				"id": "w",
				"api": "watsonx",
				"key_env": "KEY",
				"project_id_env": "PROJECT",
				"base_url": server.url,
				"iam_url": server.url + "/identity/token",
				"schema": "basic",
				"model_candidates": ["ibm/granite-4*", "ibm/granite-3*"],
				"model_exclude": ["*guardian*"],
			}
			provider = make_provider(stack, ENV, client())
			self.assertEqual(provider.resolve_model(), "ibm/granite-4-h-small")
			first, second = two_turns(provider)
			self.assertEqual(first.calls[0].id, "w1")
			self.assertEqual(second.text, "Running.")
			token_requests = [r for r in server.requests if r["path"] == "/identity/token"]
			self.assertEqual(len(token_requests), 1)
			self.assertIn("apikey=secret-key", token_requests[0]["body"])
			chat = [r for r in server.requests if r["path"] == "/ml/v1/text/chat"]
			self.assertIn("version=", chat[0]["query"])
			self.assertEqual(chat[0]["headers"]["Authorization"], "Bearer iam-token")
			self.assertEqual(chat[0]["body"]["project_id"], "proj-1")
			self.assertEqual(chat[0]["body"]["model_id"], "ibm/granite-4-h-small")
			self.assertEqual(chat[0]["body"]["tool_choice_option"], "auto")
			self.assertEqual(
				chat[0]["body"]["messages"][1]["content"], [{"type": "text", "text": "How is M-1?"}]
			)
			self.assertEqual(chat[1]["body"]["messages"][-1]["role"], "tool")


class Anthropic(unittest.TestCase):
	def test_tool_use_round_trip(self):
		routes = {
			("POST", "/v1/messages"): [
				{
					"content": [
						{"type": "text", "text": "Checking."},
						{
							"type": "tool_use",
							"id": "tu1",
							"name": "foames_get_machine",
							"input": {"machine": "M-1"},
						},
					],
					"stop_reason": "tool_use",
					"usage": {"input_tokens": 40, "output_tokens": 6},
				},
				{
					"content": [{"type": "text", "text": "Running."}],
					"stop_reason": "end_turn",
					"usage": {"input_tokens": 50, "output_tokens": 2},
				},
			]
		}
		with FakeServer(routes) as server:
			stack = {
				"id": "a",
				"api": "anthropic",
				"key_env": "KEY",
				"base_url": server.url,
				"model": "claude-sonnet-5-6",
			}
			provider = make_provider(stack, ENV, client())
			first, second = two_turns(provider)
			self.assertEqual(first.text, "Checking.")
			self.assertEqual(second.text, "Running.")
			sent = server.bodies("/v1/messages")
			self.assertEqual(sent[0]["system"], "system rules")
			self.assertIn("input_schema", sent[0]["tools"][0])
			self.assertEqual(
				sent[1]["messages"][2]["content"][0],
				{
					"type": "tool_result",
					"tool_use_id": "tu1",
					"content": '{"status": "Running"}',
					"is_error": False,
				},
			)
			self.assertEqual(header(server.requests[0], "x-api-key"), "secret-key")
			self.assertEqual(header(server.requests[0], "anthropic-version"), "2023-06-01")


class Retries(unittest.TestCase):
	def test_rate_limit_then_success(self):
		routes = {
			("POST", "/v1/messages"): [
				(429, {"error": "slow down"}, {"Retry-After": "0"}),
				{"content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn"},
			]
		}
		with FakeServer(routes) as server:
			provider = make_provider(
				{"id": "a", "api": "anthropic", "key_env": "KEY", "base_url": server.url, "model": "m"},
				ENV,
				Client(timeout=5, retries=2, sleep=lambda s: None),
			)
			provider.begin("s", "p", TOOLS)
			self.assertEqual(provider.step().text, "ok")
			self.assertEqual(len(server.requests), 2)

	def test_errors_never_carry_the_key(self):
		routes = {("POST", "/v1/messages"): [(401, {"error": "bad key"}, {})]}
		with FakeServer(routes) as server:
			provider = make_provider(
				{"id": "a", "api": "anthropic", "key_env": "KEY", "base_url": server.url, "model": "m"},
				ENV,
				client(),
			)
			provider.begin("s", "p", TOOLS)
			with self.assertRaises(Exception) as caught:
				provider.step()
			self.assertNotIn("secret-key", str(caught.exception))
			self.assertIn("401", str(caught.exception))


if __name__ == "__main__":
	unittest.main()
