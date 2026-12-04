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

"""Synthetic Codex JSONL accounting; no model requests or provider credentials."""

import json
import unittest

from foames_bench import usage


def event(input_tokens=1000, cached=500, output=100, **extra):
	return {
		"type": "turn.completed",
		"usage": {
			"input_tokens": input_tokens,
			"cached_input_tokens": cached,
			"output_tokens": output,
		},
		**extra,
	}


class TestCodexUsage(unittest.TestCase):
	def test_cached_tokens_are_a_subset_of_codex_input(self):
		text = "\n".join(json.dumps(e) for e in (event(), event(2000, 0, 300)))
		result = usage.parse(
			"codex-jsonl",
			text,
			{
				"input_per_mtok": 1,
				"cached_input_per_mtok": 0.1,
				"output_per_mtok": 10,
			},
		)
		self.assertEqual(
			(result.input_tokens, result.cached_input_tokens, result.output_tokens), (2500, 500, 400)
		)
		self.assertEqual(result.turns, 2)
		self.assertAlmostEqual(result.cost_usd, 0.00655)

	def test_cache_only_turn_does_not_also_charge_ordinary_input(self):
		result = usage.parse(
			"codex-jsonl",
			json.dumps(event(100, 100, 0)),
			{
				"input_per_mtok": 10,
				"cached_input_per_mtok": 1,
				"output_per_mtok": 20,
			},
		)
		self.assertEqual((result.input_tokens, result.cached_input_tokens), (0, 100))
		self.assertAlmostEqual(result.cost_usd, 0.0001)

	def test_intermediate_usage_does_not_double_count_final_turn_usage(self):
		intermediate = {**event(), "type": "item.updated"}
		result = usage.parse_codex_jsonl("\n".join(map(json.dumps, (intermediate, event()))))
		self.assertEqual(
			(result.input_tokens, result.cached_input_tokens, result.output_tokens), (500, 500, 100)
		)
		self.assertEqual(result.turns, 1)

	def test_invalid_counts_cannot_make_negative_or_excess_cached_usage(self):
		result = usage.parse_codex_jsonl(json.dumps(event(10, 100, -3)))
		self.assertEqual((result.input_tokens, result.cached_input_tokens, result.output_tokens), (0, 10, 0))
		result = usage.parse_codex_jsonl(json.dumps(event(-10, -5, float("inf"))))
		self.assertEqual((result.input_tokens, result.cached_input_tokens, result.output_tokens), (0, 0, 0))

	def test_missing_or_zero_placeholder_prices_stay_unknown(self):
		for prices in (None, {}, {"input_per_mtok": 0, "cached_input_per_mtok": 0, "output_per_mtok": 0}):
			with self.subTest(prices=prices):
				result = usage.parse("codex-jsonl", json.dumps(event()), prices)
				self.assertIsNone(result.cost_usd)
				self.assertEqual(result.cost_source, "unknown")

	def test_missing_and_malformed_usage_does_not_invent_token_counts(self):
		for value in (None, [], 42, "not usage"):
			with self.subTest(value=value):
				result = usage.parse_codex_jsonl(
					json.dumps({"type": "turn.completed", "usage": value, "msg": []})
				)
				self.assertEqual(
					(result.input_tokens, result.cached_input_tokens, result.output_tokens), (0, 0, 0)
				)
				self.assertIsNone(result.cost_usd)

	def test_invalid_or_incomplete_positive_tariffs_stay_unknown(self):
		for prices in (
			{"input_per_mtok": 1},
			{"input_per_mtok": -1, "output_per_mtok": 2},
			{"input_per_mtok": float("nan"), "output_per_mtok": 2},
			{"input_per_mtok": "unknown", "output_per_mtok": 2},
		):
			with self.subTest(prices=prices):
				self.assertIsNone(usage.parse("codex-jsonl", json.dumps(event()), prices).cost_usd)

	def test_reported_cost_is_not_repriced(self):
		result = usage.price(
			usage.Usage(input_tokens=100, cost_usd=0, cost_source="reported"), {"input_per_mtok": 2}
		)
		self.assertEqual((result.cost_usd, result.cost_source), (0, "reported"))
