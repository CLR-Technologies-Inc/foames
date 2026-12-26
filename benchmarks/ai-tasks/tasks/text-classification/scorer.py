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

"""Macro F1 over the eight downtime reasons; accuracy as the secondary metric."""

from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, label_metrics

METRICS = {
	"macro_f1": {
		"higher_is_better": True,
		"description": "Unweighted mean of per-reason F1 over the eight reasons.",
	},
	"accuracy": {"higher_is_better": True, "description": "Share of notes given the right reason."},
}
LABELS = None  # taken from each item's label list


def check(pred, item, ctx):
	if pred["label"] not in item.input["labels"]:
		raise Malformed(f"label {pred['label']!r} is not one of the allowed labels")
	return pred


def item_stats(pred, item, ctx):
	return {"pred": None if pred is None else pred["label"], "ref": item.reference}


def aggregate(stats, items, ctx):
	labels = items[0].input["labels"] if items else None
	return label_metrics(stats, labels)


def oracle(item, out_dir, ctx):
	return {"label": item.reference}


def examples(ctx):
	labels = ["jam", "tool change", "quality hold"]

	def it(i, ref):
		return item(f"x{i}", {"note": "n", "labels": labels}, ref)

	items = [it(1, "jam"), it(2, "jam"), it(3, "tool change"), it(4, "quality hold")]
	return [
		example(
			"all correct",
			"correct",
			items,
			[{"label": r} for r in ["jam", "jam", "tool change", "quality hold"]],
			{"macro_f1": 1.0, "accuracy": 1.0},
		),
		# jam: tp1 fp0 fn1 -> 2/3; tool change: tp1 fp1 fn0 -> 2/3; quality hold: tp1 -> 1.
		example(
			"one jam called tool change",
			"incorrect",
			items,
			[{"label": "jam"}, {"label": "tool change"}, {"label": "tool change"}, {"label": "quality hold"}],
			{"macro_f1": (2 / 3 + 2 / 3 + 1) / 3, "accuracy": 0.75},
		),
		example(
			"label outside the list, and a missing field",
			"malformed",
			items[:2],
			[{"label": "other"}, {"lbl": "jam"}],
			{"macro_f1": 0.0, "accuracy": 0.0},
			expect_rejected=2,
		),
	]
