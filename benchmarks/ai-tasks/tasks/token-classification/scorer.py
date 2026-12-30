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

"""Entity F1: micro F1 over (type, start, end) spans read from BIO tags (seqeval-style strict)."""

from foames_ai_tasks import metrics as M
from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item

METRICS = {
	"entity_f1": {"higher_is_better": True, "description": "Micro F1 over exact entity spans and types."},
	"entity_precision": {"higher_is_better": True, "description": "Micro precision over entity spans."},
	"entity_recall": {"higher_is_better": True, "description": "Micro recall over entity spans."},
}


def check(pred, item, ctx):
	if len(pred["tags"]) != len(item.input["tokens"]):
		raise Malformed(f"{len(pred['tags'])} tags for {len(item.input['tokens'])} tokens")
	return pred


def item_stats(pred, item, ctx):
	ref = M.bio_spans(item.reference["tags"])
	got = set() if pred is None else M.bio_spans(pred["tags"])
	return {"tp": len(got & ref), "fp": len(got - ref), "fn": len(ref - got)}


def aggregate(stats, items, ctx):
	tp = sum(s["tp"] for s in stats)
	fp = sum(s["fp"] for s in stats)
	fn = sum(s["fn"] for s in stats)
	p = tp / (tp + fp) if tp + fp else 0.0
	r = tp / (tp + fn) if tp + fn else 0.0
	return {"entity_f1": 2 * p * r / (p + r) if p + r else 0.0, "entity_precision": p, "entity_recall": r}


def oracle(item, out_dir, ctx):
	return {"tags": list(item.reference["tags"])}


def examples(ctx):
	tokens = ["Move", "PN-1234-A", "to", "cnc", "7", "on", "2026-03-01"]
	tags = ["O", "B-PART", "O", "B-MACHINE", "I-MACHINE", "O", "B-DATE"]
	it = item("x1", {"tokens": tokens}, {"tags": tags})
	# The machine span is cut short: 2 of 3 predicted spans right, 2 of 3 true spans found.
	short = ["O", "B-PART", "O", "B-MACHINE", "O", "O", "B-DATE"]
	return [
		example("exact", "correct", [it], [{"tags": tags}], {"entity_f1": 1.0}),
		example(
			"machine span too short",
			"incorrect",
			[it],
			[{"tags": short}],
			{"entity_f1": 2 / 3, "entity_precision": 2 / 3, "entity_recall": 2 / 3},
		),
		example("wrong length", "malformed", [it], [{"tags": ["O"]}], {"entity_f1": 0.0}),
	]
