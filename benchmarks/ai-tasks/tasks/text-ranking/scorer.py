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

"""nDCG@10 with linear gains equal to the relevance grade (0-3); MRR of the first grade-3 result."""

from foames_ai_tasks import metrics as M
from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"ndcg_at_10": {
		"higher_is_better": True,
		"description": "nDCG@10, gain = grade, discount 1/log2(rank + 1), averaged over queries.",
	},
	"mrr": {"higher_is_better": True, "description": "Mean reciprocal rank of the first grade-3 result."},
}


def check(pred, item, ctx):
	ids = [r["id"] for r in item.input["results"]]
	if sorted(pred["ranking"]) != sorted(ids):
		raise Malformed("the ranking must list every result id exactly once")
	return pred


def item_stats(pred, item, ctx):
	grades = item.reference["grades"]
	if pred is None:
		return {"ndcg": 0.0, "rr": 0.0}
	best = {k for k, g in grades.items() if g == 3}
	return {"ndcg": M.ndcg_at_k(pred["ranking"], grades, 10), "rr": M.reciprocal_rank(pred["ranking"], best)}


def aggregate(stats, items, ctx):
	return {"ndcg_at_10": mean([s["ndcg"] for s in stats]), "mrr": mean([s["rr"] for s in stats])}


def oracle(item, out_dir, ctx):
	grades = item.reference["grades"]
	ids = [r["id"] for r in item.input["results"]]
	return {"ranking": sorted(ids, key=lambda i: (-grades.get(i, 0), ids.index(i)))}


def examples(ctx):
	results = [{"id": i, "text": "t"} for i in ("a", "b", "c")]
	it = item("x1", {"query": "q", "results": results}, {"grades": {"a": 3, "b": 1}})
	# Ranking b, c, a: DCG = 1/log2(2) + 0 + 3/log2(4) = 2.5; ideal = 3 + 1/log2(3).
	return [
		example(
			"ideal order", "correct", [it], [{"ranking": ["a", "b", "c"]}], {"ndcg_at_10": 1.0, "mrr": 1.0}
		),
		example(
			"best result last",
			"incorrect",
			[it],
			[{"ranking": ["b", "c", "a"]}],
			{"ndcg_at_10": 2.5 / (3 + 1 / M.math.log2(3)), "mrr": 1 / 3},
		),
		example(
			"missing an id", "malformed", [it], [{"ranking": ["a", "b"]}], {"ndcg_at_10": 0.0, "mrr": 0.0}
		),
	]
