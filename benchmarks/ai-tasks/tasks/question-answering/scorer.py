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

"""SQuAD token F1 (best over the accepted answers); exact match as the secondary metric."""

from foames_ai_tasks import metrics as M
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"token_f1": {
		"higher_is_better": True,
		"description": "SQuAD token F1, best over accepted answers, averaged over questions.",
	},
	"exact_match": {
		"higher_is_better": True,
		"description": "Share of answers equal to an accepted answer after SQuAD normalisation.",
	},
}


def item_stats(pred, item, ctx):
	answers = item.reference["answers"]
	text = None if pred is None else pred["answer"]
	return {
		"f1": max(M.token_f1(text, a) for a in answers),
		"em": max(M.exact_match(text, a) for a in answers),
	}


def aggregate(stats, items, ctx):
	return {"token_f1": mean([s["f1"] for s in stats]), "exact_match": mean([s["em"] for s in stats])}


def oracle(item, out_dir, ctx):
	return {"answer": item.reference["answers"][0]}


def examples(ctx):
	it = item(
		"x1",
		{"procedure": "1. Torque the clamp bolts to 45 Nm.", "question": "What torque?"},
		{"answers": ["45 Nm", "45"]},
	)
	return [
		example("exact", "correct", [it], [{"answer": "45 Nm"}], {"token_f1": 1.0, "exact_match": 1.0}),
		example("number only", "correct", [it], [{"answer": "45"}], {"token_f1": 1.0, "exact_match": 1.0}),
		# Against "45 Nm" one of 3 tokens matches (F1 0.4); against "45" P = 1/3, R = 1 (F1 0.5). Best: 0.5.
		example(
			"unit spelled out",
			"incorrect",
			[it],
			[{"answer": "45 newton metres"}],
			{"token_f1": 0.5, "exact_match": 0.0},
		),
		example(
			"wrong value",
			"incorrect",
			[it],
			[{"answer": "54 Nm"}],
			{"token_f1": 2 * 0.5 * 0.5 / 1.0, "exact_match": 0.0},
		),
		example(
			"number instead of string",
			"malformed",
			[it],
			[{"answer": 45}],
			{"token_f1": 0.0, "exact_match": 0.0},
		),
	]
