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

"""Answer accuracy after normalisation; best token F1 over the accepted answers."""

import re

from foames_ai_tasks import metrics as M
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"answer_accuracy": {
		"higher_is_better": True,
		"description": "Share of answers equal to an accepted answer after normalisation.",
	},
	"token_f1": {
		"higher_is_better": True,
		"description": "Best token F1 over the accepted answers, averaged over questions.",
	},
}


def normalise(text):
	words = re.sub(r"[^a-z0-9]+", " ", text.lower()).split()
	words = [w.lstrip("0") or "0" if w.isdigit() else w for w in words]
	return " ".join(w for w in words if w not in ("the", "a", "an", "at", "it", "was"))


def item_stats(pred, item, ctx):
	answers = item.reference["answers"]
	if pred is None:
		return {"ok": 0.0, "f1": 0.0}
	got = normalise(pred["answer"])
	return {
		"ok": 1.0 if got in {normalise(a) for a in answers} else 0.0,
		"f1": max(M.token_f1(got, normalise(a)) for a in answers),
	}


def aggregate(stats, items, ctx):
	return {"answer_accuracy": mean([s["ok"] for s in stats]), "token_f1": mean([s["f1"] for s in stats])}


def oracle(item, out_dir, ctx):
	return {"answer": item.reference["answers"][0]}


def examples(ctx):
	a = item(
		"a",
		{"audio": "a.wav", "question": "Which machine is the note about?"},
		{"answers": ["press 4"], "field": "machine"},
	)
	b = item(
		"b",
		{"audio": "b.wav", "question": "At what time did the machine stop?"},
		{"answers": ["10 30", "10:30"], "field": "time"},
	)
	return [
		example(
			"right answers in other forms",
			"correct",
			[a, b],
			[{"answer": "Press 04."}, {"answer": "at 10:30"}],
			{"answer_accuracy": 1.0, "token_f1": 1.0},
		),
		# "press 9" vs "press 4": one of two tokens -> F1 0.5.
		example(
			"wrong machine number",
			"incorrect",
			[a, b],
			[{"answer": "press 9"}, {"answer": "10 30"}],
			{"answer_accuracy": 0.5, "token_f1": 0.75},
		),
		example(
			"answer is a list",
			"malformed",
			[a],
			[{"answer": ["press", 4]}],
			{"answer_accuracy": 0.0, "token_f1": 0.0},
		),
	]
