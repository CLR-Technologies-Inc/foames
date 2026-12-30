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

"""Absolute relative depth error; delta_1 (share of pixels within a factor of 1.25)."""

import math

from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"abs_rel": {
		"higher_is_better": False,
		"description": "Mean over items of the mean over pixels of |d - d*| / d*.",
	},
	"delta_1": {"higher_is_better": True, "description": "Share of pixels with max(d / d*, d* / d) < 1.25."},
}
ORACLE = {"max": 0.0}


def check(pred, item, ctx):
	ref = item.reference["depth"]
	d = pred["depth"]
	if len(d) != len(ref) or any(len(row) != len(ref[0]) for row in d):
		raise Malformed(f"depth map must be {len(ref)} rows of {len(ref[0])} values")
	if not all(math.isfinite(v) and v > 0 for row in d for v in row):
		raise Malformed("depths must be finite and positive")
	return pred


def item_stats(pred, item, ctx):
	ref = [v for row in item.reference["depth"] for v in row]
	if pred is None:  # a failed item is scored as the worst case: relative error 1, no pixel within 1.25
		return {"abs_rel": 1.0, "delta_1": 0.0}
	got = [v for row in pred["depth"] for v in row]
	return {
		"abs_rel": mean([abs(p - r) / r for p, r in zip(got, ref, strict=False)]),
		"delta_1": mean([1.0 if max(p / r, r / p) < 1.25 else 0.0 for p, r in zip(got, ref, strict=False)]),
	}


def aggregate(stats, items, ctx):
	return {"abs_rel": mean([s["abs_rel"] for s in stats]), "delta_1": mean([s["delta_1"] for s in stats])}


def oracle(item, out_dir, ctx):
	return {"depth": item.reference["depth"]}


def examples(ctx):
	it = item("x1", {"image": "x.png", "camera_height_m": 1.2}, {"depth": [[1.0, 1.0], [0.8, 0.8]]})
	return [
		example(
			"exact depth",
			"correct",
			[it],
			[{"depth": [[1.0, 1.0], [0.8, 0.8]]}],
			{"abs_rel": 0.0, "delta_1": 1.0},
		),
		# 1.1 / 1.0 -> 0.1 twice; 1.1 / 0.8 -> 0.375 twice and ratio 1.375 >= 1.25.
		example(
			"flat guess at 1.1 m",
			"incorrect",
			[it],
			[{"depth": [[1.1, 1.1], [1.1, 1.1]]}],
			{"abs_rel": (0.1 + 0.1 + 0.375 + 0.375) / 4, "delta_1": 0.5},
		),
		example(
			"wrong shape and a negative depth",
			"malformed",
			[it, it],
			[{"depth": [[1.0]]}, {"depth": [[1.0, -1.0], [0.8, 0.8]]}],
			{"abs_rel": 1.0, "delta_1": 0.0},
			expect_rejected=2,
		),
	]
