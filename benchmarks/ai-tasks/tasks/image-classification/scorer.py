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

"""Macro F1 over good and defective; accuracy and recall on defective parts as secondaries."""

from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, label_metrics

METRICS = {
	"macro_f1": {"higher_is_better": True, "description": "Mean of the F1 for good and for defective."},
	"accuracy": {"higher_is_better": True, "description": "Share of patches labelled correctly."},
	"defective_recall": {
		"higher_is_better": True,
		"description": "Share of defective patches labelled defective.",
	},
}
LABELS = ["good", "defective"]


def check(pred, item, ctx):
	if pred["label"] not in LABELS:
		raise Malformed(f"label {pred['label']!r} is not good or defective")
	return pred


def item_stats(pred, item, ctx):
	return {"pred": None if pred is None else pred["label"], "ref": item.reference}


def aggregate(stats, items, ctx):
	out = label_metrics(stats, LABELS)
	bad = [s for s in stats if s["ref"] == "defective"]
	out["defective_recall"] = sum(s["pred"] == "defective" for s in bad) / len(bad) if bad else 0.0
	return out


def oracle(item, out_dir, ctx):
	return {"label": item.reference}


def examples(ctx):
	inp = {"image": "x.png", "labels": LABELS}
	items = [item(f"x{i}", inp, r) for i, r in enumerate(["good", "good", "defective", "defective"])]
	return [
		example(
			"all correct",
			"correct",
			items,
			[{"label": i.reference} for i in items],
			{"macro_f1": 1.0, "accuracy": 1.0, "defective_recall": 1.0},
		),
		# good: tp2 fp1 -> P 2/3 R 1 F1 0.8; defective: tp1 fn1 -> P 1 R 0.5 F1 2/3.
		example(
			"one defect missed",
			"incorrect",
			items,
			[{"label": "good"}, {"label": "good"}, {"label": "good"}, {"label": "defective"}],
			{"macro_f1": (0.8 + 2 / 3) / 2, "accuracy": 0.75, "defective_recall": 0.5},
		),
		example(
			"label outside the list",
			"malformed",
			items[2:],
			[{"label": "scrap"}, {"label": 3}],
			{"macro_f1": 0.0, "defective_recall": 0.0},
			expect_rejected=2,
		),
	]
