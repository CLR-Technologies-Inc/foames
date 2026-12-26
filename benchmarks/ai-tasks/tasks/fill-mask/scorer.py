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

"""Top-5 accuracy: the masked term is among the candidates (case-insensitive, trimmed)."""

from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"top5_accuracy": {
		"higher_is_better": True,
		"description": "Share of items whose term is among the up to five candidates.",
	},
	"top1_accuracy": {
		"higher_is_better": True,
		"description": "Share of items whose first candidate is the term.",
	},
}


def _norm(word):
	return word.strip().lower().strip(".,;:")


def item_stats(pred, item, ctx):
	if pred is None:
		return {"top5": 0.0, "top1": 0.0}
	cands = [_norm(c) for c in pred["candidates"][:5]]
	term = item.reference["term"]
	return {"top5": float(term in cands), "top1": float(bool(cands) and cands[0] == term)}


def aggregate(stats, items, ctx):
	return {
		"top5_accuracy": mean([s["top5"] for s in stats]),
		"top1_accuracy": mean([s["top1"] for s in stats]),
	}


def oracle(item, out_dir, ctx):
	return {"candidates": [item.reference["term"]]}


def examples(ctx):
	it = item("x1", {"text": "Clean off the [MASK] before the next pass."}, {"term": "slag"})
	return [
		example(
			"first guess",
			"correct",
			[it],
			[{"candidates": ["Slag", "spatter"]}],
			{"top5_accuracy": 1.0, "top1_accuracy": 1.0},
		),
		example(
			"fifth guess",
			"correct",
			[it],
			[{"candidates": ["dust", "oil", "rust", "paint", "slag"]}],
			{"top5_accuracy": 1.0, "top1_accuracy": 0.0},
		),
		example(
			"not among five",
			"incorrect",
			[it],
			[{"candidates": ["dust", "oil"]}],
			{"top5_accuracy": 0.0, "top1_accuracy": 0.0},
		),
		example(
			"six candidates",
			"malformed",
			[it],
			[{"candidates": ["a", "b", "c", "d", "e", "slag"]}],
			{"top5_accuracy": 0.0},
		),
	]
