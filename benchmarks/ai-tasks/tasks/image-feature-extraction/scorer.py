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

"""Recall@10 of the same-family gallery photos when the gallery is ranked by cosine similarity; MRR."""

import math

from foames_ai_tasks import metrics as M
from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"recall_at_10": {
		"higher_is_better": True,
		"description": "Share of same-family photos among the 10 nearest by cosine similarity, averaged over queries.",
	},
	"mrr": {"higher_is_better": True, "description": "Mean reciprocal rank of the first same-family photo."},
}


def check(pred, item, ctx):
	q = pred["query_embedding"]
	ps = pred["gallery_embeddings"]
	if len(ps) != len(item.input["gallery"]):
		raise Malformed(f"{len(ps)} gallery vectors for {len(item.input['gallery'])} gallery photos")
	if any(len(v) != len(q) for v in ps):
		raise Malformed("gallery vectors and the query vector differ in length")
	if not all(math.isfinite(x) for v in [q, *ps] for x in v):
		raise Malformed("non-finite vector component")
	return pred


def item_stats(pred, item, ctx):
	relevant = set(item.reference["relevant"])
	if pred is None:
		return {"recall": 0.0, "rr": 0.0}
	ids = [p["id"] for p in item.input["gallery"]]
	ranked = M.rank_by_cosine(
		pred["query_embedding"], dict(zip(ids, pred["gallery_embeddings"], strict=False))
	)
	return {"recall": M.recall_at_k(ranked, relevant, 10), "rr": M.reciprocal_rank(ranked, relevant)}


def aggregate(stats, items, ctx):
	return {"recall_at_10": mean([s["recall"] for s in stats]), "mrr": mean([s["rr"] for s in stats])}


def oracle(item, out_dir, ctx):
	relevant = set(item.reference["relevant"])
	return {
		"query_embedding": [1.0, 0.0],
		"gallery_embeddings": [
			[1.0, 0.0] if p["id"] in relevant else [0.0, 1.0] for p in item.input["gallery"]
		],
	}


def examples(ctx):
	gallery = [{"id": f"g{i}", "image": f"g{i}.png"} for i in range(12)]
	it = item(
		"x1", {"query": "q.png", "gallery": gallery}, {"relevant": ["g0", "g11"], "family": "pit-small"}
	)
	near = [[1.0, 0.0] if i in (0, 11) else [0.0, 1.0] for i in range(12)]
	# g11 is pushed to rank 12: query [1, 0], g0 = [1, 0], others [1, 1] (cos 0.71), g11 = [0, 1].
	far = [[1.0, 0.0]] + [[1.0, 1.0]] * 10 + [[0.0, 1.0]]
	return [
		example(
			"same family nearest",
			"correct",
			[it],
			[{"query_embedding": [1.0, 0.0], "gallery_embeddings": near}],
			{"recall_at_10": 1.0, "mrr": 1.0},
		),
		example(
			"one match ranked 12th",
			"incorrect",
			[it],
			[{"query_embedding": [1.0, 0.0], "gallery_embeddings": far}],
			{"recall_at_10": 0.5, "mrr": 1.0},
		),
		example(
			"too few gallery vectors",
			"malformed",
			[it],
			[{"query_embedding": [1.0], "gallery_embeddings": [[1.0]]}],
			{"recall_at_10": 0.0, "mrr": 0.0},
		),
	]
