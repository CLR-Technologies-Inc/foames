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

"""Filtered mean reciprocal rank of the held-out tail; Hits@1 and Hits@3 as secondaries."""

from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"mrr": {
		"higher_is_better": True,
		"description": "Mean of 1 / rank of the true tail among the candidates (other true tails removed).",
	},
	"hits_at_1": {
		"higher_is_better": True,
		"description": "Share of queries with the true tail ranked first.",
	},
	"hits_at_3": {
		"higher_is_better": True,
		"description": "Share of queries with the true tail in the top three.",
	},
}


def check(pred, item, ctx):
	if sorted(pred["ranking"]) != sorted(item.input["candidates"]):
		raise Malformed("the ranking must list every candidate exactly once")
	return pred


def item_stats(pred, item, ctx):
	if pred is None:
		return {"rr": 0.0, "h1": 0.0, "h3": 0.0}
	rank = pred["ranking"].index(item.reference["tail"]) + 1
	return {"rr": 1 / rank, "h1": 1.0 if rank == 1 else 0.0, "h3": 1.0 if rank <= 3 else 0.0}


def aggregate(stats, items, ctx):
	return {
		"mrr": mean([s["rr"] for s in stats]),
		"hits_at_1": mean([s["h1"] for s in stats]),
		"hits_at_3": mean([s["h3"] for s in stats]),
	}


def oracle(item, out_dir, ctx):
	t = item.reference["tail"]
	return {"ranking": [t] + [c for c in item.input["candidates"] if c != t]}


def examples(ctx):
	inp = {
		"nodes": [],
		"edges": [],
		"query": {"head": "p1", "relation": "made_of"},
		"candidates": ["m1", "m2", "m3", "m4"],
	}
	it = item("x1", inp, {"tail": "m3"})
	return [
		example(
			"true tail first",
			"correct",
			[it],
			[{"ranking": ["m3", "m1", "m2", "m4"]}],
			{"mrr": 1.0, "hits_at_1": 1.0, "hits_at_3": 1.0},
		),
		example(
			"true tail fourth",
			"incorrect",
			[it],
			[{"ranking": ["m1", "m2", "m4", "m3"]}],
			{"mrr": 0.25, "hits_at_1": 0.0, "hits_at_3": 0.0},
		),
		example("a candidate missing", "malformed", [it], [{"ranking": ["m3", "m1"]}], {"mrr": 0.0}),
	]
