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

"""Spearman's rho between predicted scores and the 0-5 grades (ties at average rank); Pearson."""

import math

from foames_ai_tasks import metrics as M
from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item

METRICS = {
	"spearman": {
		"higher_is_better": True,
		"description": "Spearman rank correlation with the similarity grades over the split.",
	},
	"pearson": {"higher_is_better": True, "description": "Pearson correlation with the grades."},
}


def check(pred, item, ctx):
	if not math.isfinite(pred["score"]):
		raise Malformed("score is not finite")
	return pred


def item_stats(pred, item, ctx):
	# A failed pair gets the lowest possible score, ranking it as least similar.
	return {"pred": -1e9 if pred is None else float(pred["score"]), "ref": item.reference["grade"]}


def aggregate(stats, items, ctx):
	p = [s["pred"] for s in stats]
	r = [s["ref"] for s in stats]
	failed_free = [(a, b) for a, b in zip(p, r, strict=False)]
	return {
		"spearman": M.spearman(p, r),
		"pearson": M.pearson([a for a, _ in failed_free], [b for _, b in failed_free]),
	}


def oracle(item, out_dir, ctx):
	return {"score": float(item.reference["grade"])}


def examples(ctx):
	items = [item(f"x{i}", {"text_a": "a", "text_b": "b"}, {"grade": g}) for i, g in enumerate([0, 2, 5])]
	return [
		example(
			"same order",
			"correct",
			items,
			[{"score": 0.1}, {"score": 0.5}, {"score": 0.9}],
			{"spearman": 1.0},
		),
		# Ranks 2, 1, 3 against 1, 2, 3: rho = 1 - 6 * 2 / (3 * 8) = 0.5.
		example(
			"two swapped",
			"incorrect",
			items,
			[{"score": 0.5}, {"score": 0.1}, {"score": 0.9}],
			{"spearman": 0.5},
		),
		example("score as text", "malformed", items[:1], [{"score": "high"}], {}),
	]
