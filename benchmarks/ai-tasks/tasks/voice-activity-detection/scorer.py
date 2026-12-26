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

"""Frame-level speech F1 over 10 ms frames, counts summed over the split."""

import math

from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item

METRICS = {
	"frame_f1": {
		"higher_is_better": True,
		"description": "F1 of speech frames (10 ms), true and false positives summed over the split.",
	},
	"frame_precision": {
		"higher_is_better": True,
		"description": "Share of frames marked speech that are speech.",
	},
	"frame_recall": {"higher_is_better": True, "description": "Share of speech frames marked speech."},
}
FRAME_S = 0.01


def _frames(segments, n):
	on = [False] * n
	for start, end in segments:
		for f in range(max(0, math.floor(start / FRAME_S + 0.5)), min(n, math.floor(end / FRAME_S + 0.5))):
			on[f] = True
	return on


def check(pred, item, ctx):
	dur = item.input["duration_s"]
	for seg in pred["segments"]:
		if (
			len(seg) != 2
			or not all(math.isfinite(v) for v in seg)
			or not (0 <= seg[0] < seg[1] <= dur + 1e-6)
		):
			raise Malformed(f"segment {seg!r} is not [start, end] with 0 <= start < end <= {dur}")
	return pred


def item_stats(pred, item, ctx):
	n = round(item.input["duration_s"] / FRAME_S)
	ref = _frames(item.reference["segments"], n)
	got = _frames([] if pred is None else pred["segments"], n)
	return {
		"tp": sum(1 for g, r in zip(got, ref, strict=False) if g and r),
		"fp": sum(1 for g, r in zip(got, ref, strict=False) if g and not r),
		"fn": sum(1 for g, r in zip(got, ref, strict=False) if r and not g),
	}


def aggregate(stats, items, ctx):
	tp, fp, fn = (sum(s[k] for s in stats) for k in ("tp", "fp", "fn"))
	p = tp / (tp + fp) if tp + fp else 0.0
	r = tp / (tp + fn) if tp + fn else 0.0
	return {"frame_f1": 2 * p * r / (p + r) if p + r else 0.0, "frame_precision": p, "frame_recall": r}


def oracle(item, out_dir, ctx):
	return {"segments": item.reference["segments"]}


def examples(ctx):
	it = item("x1", {"audio": "x.wav", "duration_s": 1.0}, {"segments": [[0.2, 0.6]]})  # 40 speech frames
	return [
		example(
			"exact segment",
			"correct",
			[it],
			[{"segments": [[0.2, 0.6]]}],
			{"frame_f1": 1.0, "frame_precision": 1.0, "frame_recall": 1.0},
		),
		# predicted 0.4-0.8: 20 frames right, 20 false; recall 0.5, precision 0.5.
		example(
			"segment late by 0.2 s",
			"incorrect",
			[it],
			[{"segments": [[0.4, 0.8]]}],
			{"frame_f1": 0.5, "frame_precision": 0.5, "frame_recall": 0.5},
		),
		example(
			"end before start, past the end",
			"malformed",
			[it, it],
			[{"segments": [[0.6, 0.2]]}, {"segments": [[0.2, 1.5]]}],
			{"frame_f1": 0.0},
			expect_rejected=2,
		),
	]
