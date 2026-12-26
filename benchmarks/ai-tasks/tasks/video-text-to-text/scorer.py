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

"""Answer accuracy (the skipped step, or none); F1 of saying that some step was skipped."""

from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"answer_accuracy": {
		"higher_is_better": True,
		"description": "Share of clips where the answer names the skipped step (or none) correctly.",
	},
	"skip_detection_f1": {
		"higher_is_better": True,
		"description": "F1 of flagging a clip as having a skipped step, whichever step is named.",
	},
}


def _norm(text):
	return " ".join(text.lower().strip(" .").split())


def check(pred, item, ctx):
	allowed = {_norm(s) for s in item.input["steps"]} | {"none"}
	if _norm(pred["answer"]) not in allowed:
		raise Malformed(f"answer {pred['answer']!r} is not a listed step or none")
	return pred


def item_stats(pred, item, ctx):
	ref = item.reference["answer"]
	got = None if pred is None else _norm(pred["answer"])
	return {
		"ok": 1.0 if got == ref else 0.0,
		"flag": got is not None and got != "none",
		"skip": ref != "none",
	}


def aggregate(stats, items, ctx):
	tp = sum(1 for s in stats if s["flag"] and s["skip"])
	fp = sum(1 for s in stats if s["flag"] and not s["skip"])
	fn = sum(1 for s in stats if not s["flag"] and s["skip"])
	f1 = 2 * tp / (2 * tp + fp + fn) if tp else 0.0
	return {"answer_accuracy": mean([s["ok"] for s in stats]), "skip_detection_f1": f1}


def oracle(item, out_dir, ctx):
	return {"answer": item.reference["answer"]}


def examples(ctx):
	steps = ["fit relay", "fit fuse", "fit capacitor"]
	a = item("a", {"video": "a", "steps": steps, "question": "q"}, {"answer": "fit fuse"})
	b = item("b", {"video": "b", "steps": steps, "question": "q"}, {"answer": "none"})
	return [
		example(
			"right step and none",
			"correct",
			[a, b],
			[{"answer": "Fit fuse."}, {"answer": "none"}],
			{"answer_accuracy": 1.0, "skip_detection_f1": 1.0},
		),
		# a: flagged with the wrong step (tp for detection, wrong answer); b: false flag.
		example(
			"wrong step, false skip",
			"incorrect",
			[a, b],
			[{"answer": "fit relay"}, {"answer": "fit capacitor"}],
			{"answer_accuracy": 0.0, "skip_detection_f1": 2 / 3},
		),
		example(
			"step not in the instruction",
			"malformed",
			[a],
			[{"answer": "fit heat sink"}],
			{"answer_accuracy": 0.0, "skip_detection_f1": 0.0},
		),
	]
