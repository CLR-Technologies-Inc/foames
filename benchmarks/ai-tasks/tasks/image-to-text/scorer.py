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

"""Character error rate over the split; share of printed lines read exactly as secondary."""

from foames_ai_tasks import metrics as M
from foames_ai_tasks.taskkit import example, item

METRICS = {
	"cer": {
		"higher_is_better": False,
		"description": "Total character edits / total reference characters (upper case, spaces collapsed).",
	},
	"line_accuracy": {
		"higher_is_better": True,
		"description": "Share of printed lines that appear exactly in the same position of the output.",
	},
}
ORACLE = {"max": 0.0}


def _lines(text):
	return [" ".join(line.upper().split()) for line in (text or "").splitlines() if line.strip()]


def item_stats(pred, item, ctx):
	text = None if pred is None else pred["text"]
	ref = M.cer_chars(item.reference)
	got, want = _lines(text), _lines(item.reference)
	return {
		"edits": M.edit_distance(M.cer_chars(text), ref),
		"length": len(ref),
		"lines_ok": sum(1 for i, w in enumerate(want) if i < len(got) and got[i] == w),
		"lines": len(want),
	}


def aggregate(stats, items, ctx):
	length = sum(s["length"] for s in stats)
	lines = sum(s["lines"] for s in stats)
	return {
		"cer": sum(s["edits"] for s in stats) / length if length else 0.0,
		"line_accuracy": sum(s["lines_ok"] for s in stats) / lines if lines else 0.0,
	}


def oracle(item, out_dir, ctx):
	return {"text": item.reference}


def examples(ctx):
	it = item("x1", {"image": "x.png"}, "PN-4471-B\nSN 2611-0423")  # 22 characters with the joining space
	return [
		example(
			"exact, lower case",
			"correct",
			[it],
			[{"text": "pn-4471-b\nsn  2611-0423"}],
			{"cer": 0.0, "line_accuracy": 1.0},
		),
		example(
			"one digit misread",
			"incorrect",
			[it],
			[{"text": "PN-4471-B\nSN 2611-0428"}],
			{"cer": 1 / 22, "line_accuracy": 0.5},
		),
		example(
			"text is not a string",
			"malformed",
			[it],
			[{"text": ["PN-4471-B"]}],
			{"cer": 1.0, "line_accuracy": 0.0},
		),
	]
