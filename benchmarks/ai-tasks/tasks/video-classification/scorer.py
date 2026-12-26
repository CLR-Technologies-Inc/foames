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

"""Macro F1 over the four cell states; accuracy as the secondary metric."""

from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, label_metrics

METRICS = {
	"macro_f1": {
		"higher_is_better": True,
		"description": "Unweighted mean of per-state F1 over the four states.",
	},
	"accuracy": {"higher_is_better": True, "description": "Share of clips given the right state."},
}
LABELS = ["idle", "jammed", "running", "stopped"]


def check(pred, item, ctx):
	if pred["label"] not in LABELS:
		raise Malformed(f"label {pred['label']!r} is not a cell state")
	return pred


def item_stats(pred, item, ctx):
	return {"pred": None if pred is None else pred["label"], "ref": item.reference}


def aggregate(stats, items, ctx):
	return label_metrics(stats, LABELS)


def oracle(item, out_dir, ctx):
	return {"label": item.reference}


def examples(ctx):
	items = [item(f"x{i}", {"video": "v", "labels": LABELS}, r) for i, r in enumerate(LABELS)]
	return [
		example(
			"all correct",
			"correct",
			items,
			[{"label": r} for r in LABELS],
			{"macro_f1": 1.0, "accuracy": 1.0},
		),
		# idle called running: idle F1 0, running tp1 fp1 -> 2/3, jammed 1, stopped 1.
		example(
			"idle called running",
			"incorrect",
			items,
			[{"label": r} for r in ["running", "jammed", "running", "stopped"]],
			{"macro_f1": (0 + 1 + 2 / 3 + 1) / 4, "accuracy": 0.75},
		),
		example("unknown state", "malformed", items[:1], [{"label": "paused"}], {"macro_f1": 0.0}),
	]
