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

"""Answer accuracy after normalisation; accuracy on yes/no and on count questions separately."""

import re

from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"answer_accuracy": {
		"higher_is_better": True,
		"description": "Share of answers equal to the reference after normalisation.",
	},
	"yes_no_accuracy": {"higher_is_better": True, "description": "Answer accuracy on the yes/no questions."},
	"count_accuracy": {"higher_is_better": True, "description": "Answer accuracy on the count questions."},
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
}


def normalise(text):
	t = re.sub(r"[^a-z0-9 ]", " ", text.lower()).split()
	if not t:
		return ""
	return WORDS.get(t[0], t[0])


def item_stats(pred, item, ctx):
	ok = pred is not None and normalise(pred["answer"]) == item.reference["answer"]
	return {"ok": 1.0 if ok else 0.0, "kind": item.reference["kind"]}


def aggregate(stats, items, ctx):
	return {
		"answer_accuracy": mean([s["ok"] for s in stats]),
		"yes_no_accuracy": mean([s["ok"] for s in stats if s["kind"] == "yes-no"]),
		"count_accuracy": mean([s["ok"] for s in stats if s["kind"] == "count"]),
	}


def oracle(item, out_dir, ctx):
	return {"answer": item.reference["answer"]}


def examples(ctx):
	a = item("a", {"image": "a.png", "question": "Is the relay fitted?"}, {"answer": "no", "kind": "yes-no"})
	b = item(
		"b",
		{"image": "b.png", "question": "How many components are missing?"},
		{"answer": "2", "kind": "count"},
	)
	return [
		example(
			"right answers in loose wording",
			"correct",
			[a, b],
			[{"answer": "No."}, {"answer": "two"}],
			{"answer_accuracy": 1.0, "yes_no_accuracy": 1.0, "count_accuracy": 1.0},
		),
		example(
			"count off by one",
			"incorrect",
			[a, b],
			[{"answer": "no"}, {"answer": "1"}],
			{"answer_accuracy": 0.5, "yes_no_accuracy": 1.0, "count_accuracy": 0.0},
		),
		example(
			"answer is not a string",
			"malformed",
			[a, b],
			[{"answer": False}, {"answer": 2}],
			{"answer_accuracy": 0.0},
			expect_rejected=2,
		),
	]
