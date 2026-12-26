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

"""Macro F1 over the four sound classes; accuracy and recall of abnormal sounds as secondaries."""

from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, label_metrics

METRICS = {
	"macro_f1": {
		"higher_is_better": True,
		"description": "Unweighted mean of per-class F1 over the four classes.",
	},
	"accuracy": {"higher_is_better": True, "description": "Share of clips given the right class."},
	"abnormal_recall": {
		"higher_is_better": True,
		"description": "Share of fault clips given any fault label.",
	},
}
LABELS = ["bearing fault", "imbalance", "loose part", "normal"]


def check(pred, item, ctx):
	if pred["label"] not in LABELS:
		raise Malformed(f"label {pred['label']!r} is not one of {LABELS}")
	return pred


def item_stats(pred, item, ctx):
	return {"pred": None if pred is None else pred["label"], "ref": item.reference}


def aggregate(stats, items, ctx):
	out = label_metrics(stats, LABELS)
	faults = [s for s in stats if s["ref"] != "normal"]
	out["abnormal_recall"] = (
		sum(1 for s in faults if s["pred"] not in (None, "normal")) / len(faults) if faults else 0.0
	)
	return out


def oracle(item, out_dir, ctx):
	return {"label": item.reference}


def examples(ctx):
	items = [item(f"x{i}", {"audio": "x.wav", "labels": LABELS}, r) for i, r in enumerate(LABELS)]
	return [
		example(
			"all correct",
			"correct",
			items,
			[{"label": r} for r in LABELS],
			{"macro_f1": 1.0, "accuracy": 1.0, "abnormal_recall": 1.0},
		),
		# imbalance called bearing fault: bearing tp1 fp1 -> 2/3, imbalance 0, loose 1, normal 1.
		example(
			"imbalance called bearing fault",
			"incorrect",
			items,
			[{"label": r} for r in ["bearing fault", "bearing fault", "loose part", "normal"]],
			{"macro_f1": (2 / 3 + 0 + 1 + 1) / 4, "accuracy": 0.75, "abnormal_recall": 1.0},
		),
		example(
			"unknown class",
			"malformed",
			items[:1],
			[{"label": "cavitation"}],
			{"macro_f1": 0.0, "abnormal_recall": 0.0},
		),
	]
