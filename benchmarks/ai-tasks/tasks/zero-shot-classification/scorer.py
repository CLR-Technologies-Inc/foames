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

"""Macro F1 over the test categories; accuracy as the secondary metric."""

from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, label_metrics

METRICS = {
	"macro_f1": {
		"higher_is_better": True,
		"description": "Unweighted mean of per-category F1 over the split's categories.",
	},
	"accuracy": {"higher_is_better": True, "description": "Share of descriptions given the right category."},
}


def check(pred, item, ctx):
	names = [c["name"] for c in item.input["categories"]]
	if pred["category"] not in names:
		raise Malformed(f"{pred['category']!r} is not a candidate category")
	return pred


def item_stats(pred, item, ctx):
	return {"pred": None if pred is None else pred["category"], "ref": item.reference}


def aggregate(stats, items, ctx):
	labels = sorted({c["name"] for i in items for c in i.input["categories"]})
	return label_metrics(stats, labels)


def oracle(item, out_dir, ctx):
	return {"category": item.reference}


def examples(ctx):
	cats = [{"name": "flash", "definition": "d"}, {"name": "corrosion", "definition": "d"}]
	a = item("x1", {"description": "thin fin at the seam", "categories": cats}, "flash")
	b = item("x2", {"description": "orange powder", "categories": cats}, "corrosion")
	return [
		example(
			"both right",
			"correct",
			[a, b],
			[{"category": "flash"}, {"category": "corrosion"}],
			{"macro_f1": 1.0, "accuracy": 1.0},
		),
		# Both called flash: flash F1 = 2/3, corrosion F1 = 0.
		example(
			"both flash",
			"incorrect",
			[a, b],
			[{"category": "flash"}, {"category": "flash"}],
			{"macro_f1": 1 / 3, "accuracy": 0.5},
		),
		example("not a candidate", "malformed", [a], [{"category": "rust"}], {"accuracy": 0.0}),
	]
