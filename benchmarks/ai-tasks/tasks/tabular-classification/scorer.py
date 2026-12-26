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

"""PR-AUC (average precision, positives = failures); ROC AUC and Brier score as secondary."""

from foames_ai_tasks import metrics as M
from foames_ai_tasks.taskkit import example, item

METRICS = {
	"pr_auc": {
		"higher_is_better": True,
		"description": "Average precision of the failure probabilities, failures as positives.",
	},
	"roc_auc": {"higher_is_better": True, "description": "Area under the ROC curve (ties count one half)."},
	"brier": {"higher_is_better": False, "description": "Mean squared error of the probabilities."},
}


def item_stats(pred, item, ctx):
	return {"p": None if pred is None else float(pred["fail_probability"]), "y": item.reference["fail"]}


def roc_auc(scores, labels):
	"""Mann-Whitney form: the chance a random failure scores above a random pass, ties one half."""
	ranks = M.ranks(scores)
	n_pos = sum(1 for y in labels if y)
	n_neg = len(labels) - n_pos
	if not n_pos or not n_neg:
		return 0.5
	rank_sum = sum(r for r, y in zip(ranks, labels, strict=False) if y)
	return (rank_sum - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg)


def aggregate(stats, items, ctx):
	labels = [s["y"] for s in stats]
	# A failed item is ranked last for PR-AUC, scored 0 for ROC AUC and as the worst guess for Brier.
	scores = [s["p"] for s in stats]
	filled = [-1.0 if p is None else p for p in scores]
	brier = sum(((1 - y) if p is None else (p - y)) ** 2 for p, y in zip(scores, labels, strict=False)) / len(
		labels
	)
	return {"pr_auc": M.average_precision(scores, labels), "roc_auc": roc_auc(filled, labels), "brier": brier}


def oracle(item, out_dir, ctx):
	return {"fail_probability": float(item.reference["fail"])}


def examples(ctx):
	f = {
		"barrel_temp_c": 235,
		"hold_pressure_bar": 580,
		"cycle_time_s": 28,
		"mold_temp_c": 58,
		"ambient_humidity_pct": 50,
		"resin_moisture_pct": 0.1,
		"cavity": 1,
		"shift": "day",
	}
	items = [item(f"x{i}", {"features": f}, {"fail": y}) for i, y in enumerate([1, 0, 1, 0])]
	# Ranking 1, 0, 1, 0 by score: precision at the positives is 1/1 and 2/3, AP = (1 + 2/3) / 2.
	return [
		example(
			"separates",
			"correct",
			items,
			[{"fail_probability": p} for p in (0.9, 0.1, 0.8, 0.2)],
			{"pr_auc": 1.0, "roc_auc": 1.0},
		),
		example(
			"one negative above a positive",
			"incorrect",
			items,
			[{"fail_probability": p} for p in (0.9, 0.7, 0.6, 0.1)],
			{"pr_auc": (1 + 2 / 3) / 2, "roc_auc": 0.75},
		),
		example("probability above 1", "malformed", items[:1], [{"fail_probability": 1.5}], {"pr_auc": 1.0}),
	]
