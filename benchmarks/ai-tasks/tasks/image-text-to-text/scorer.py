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

"""Answer accuracy after normalisation; accuracy on the counting questions as secondary."""

import re

from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"answer_accuracy": {
		"higher_is_better": True,
		"description": "Share of answers equal to the reference after normalisation.",
	},
	"count_accuracy": {
		"higher_is_better": True,
		"description": "Answer accuracy on the tool-count and bin-count questions.",
	},
}
WORDS = {
	"zero": "0",
	"none": "0",
	"one": "1",
	"two": "2",
	"three": "3",
	"four": "4",
	"five": "5",
	"y": "yes",
	"n": "no",
	"grey": "gray",
}


def normalise(text):
	t = re.sub(r"[^a-z0-9 ]", " ", text.lower()).split()
	t = [w for w in t if w not in ("the", "a", "it", "is", "bin")]
	return WORDS.get(t[0], t[0]) if t else ""


def item_stats(pred, item, ctx):
	ok = pred is not None and normalise(pred["answer"]) == item.reference["answer"]
	return {"ok": 1.0 if ok else 0.0, "count": item.reference["kind"].endswith("count")}


def aggregate(stats, items, ctx):
	return {
		"answer_accuracy": mean([s["ok"] for s in stats]),
		"count_accuracy": mean([s["ok"] for s in stats if s["count"]]),
	}


def oracle(item, out_dir, ctx):
	return {"answer": item.reference["answer"]}


def examples(ctx):
	a = item(
		"a",
		{"image": "a.png", "question": "What colour is the leftmost parts bin?"},
		{"answer": "blue", "kind": "bin-colour"},
	)
	b = item(
		"b",
		{"image": "b.png", "question": "How many tools are on the bench?"},
		{"answer": "3", "kind": "tool-count"},
	)
	return [
		example(
			"right answers in loose wording",
			"correct",
			[a, b],
			[{"answer": "It is blue."}, {"answer": "Three"}],
			{"answer_accuracy": 1.0, "count_accuracy": 1.0},
		),
		example(
			"wrong colour",
			"incorrect",
			[a, b],
			[{"answer": "red"}, {"answer": "3"}],
			{"answer_accuracy": 0.5, "count_accuracy": 1.0},
		),
		example(
			"missing answer field",
			"malformed",
			[a, b],
			[{"text": "blue"}, {"answer": None}],
			{"answer_accuracy": 0.0},
			expect_rejected=2,
		),
	]
