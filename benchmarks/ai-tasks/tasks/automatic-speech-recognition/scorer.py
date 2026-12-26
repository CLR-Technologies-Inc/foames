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

"""Word error rate over the split; character error rate as the secondary metric."""

from foames_ai_tasks import metrics as M
from foames_ai_tasks.taskkit import example, item

METRICS = {
	"wer": {
		"higher_is_better": False,
		"description": "Total word edits / total reference words (lower case, punctuation removed).",
	},
	"cer": {"higher_is_better": False, "description": "Total character edits / total reference characters."},
}
ORACLE = {"max": 0.0}


def _chars(text):
	return list(" ".join(M.wer_tokens(text)))


def item_stats(pred, item, ctx):
	text = None if pred is None else pred["text"]
	ref = item.reference["text"]
	return {
		"w_err": M.edit_distance(M.wer_tokens(text), M.wer_tokens(ref)),
		"w_len": len(M.wer_tokens(ref)),
		"c_err": M.edit_distance(_chars(text), _chars(ref)),
		"c_len": len(_chars(ref)),
	}


def aggregate(stats, items, ctx):
	wl = sum(s["w_len"] for s in stats)
	cl = sum(s["c_len"] for s in stats)
	return {
		"wer": sum(s["w_err"] for s in stats) / wl if wl else 0.0,
		"cer": sum(s["c_err"] for s in stats) / cl if cl else 0.0,
	}


def oracle(item, out_dir, ctx):
	return {"text": item.reference["text"]}


def examples(ctx):
	it = item("x1", {"audio": "x.wav"}, {"text": "press 4 down 20 minutes jam"})  # 6 words, 27 characters
	return [
		example(
			"exact, other casing",
			"correct",
			[it],
			[{"text": "Press 4 down 20 minutes, jam."}],
			{"wer": 0.0, "cer": 0.0},
		),
		example(
			"one word wrong",
			"incorrect",
			[it],
			[{"text": "press 4 down 30 minutes jam"}],
			{"wer": 1 / 6, "cer": 1 / 27},
		),
		example("text is missing", "malformed", [it], [{"transcript": "press 4"}], {"wer": 1.0, "cer": 1.0}),
	]
