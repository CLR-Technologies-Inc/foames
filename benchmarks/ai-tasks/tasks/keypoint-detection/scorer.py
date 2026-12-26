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

"""PCK at 10 % of the plate width; mean pixel error as the secondary metric."""

import math

from foames_ai_tasks import metrics as M
from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"pck_10": {
		"higher_is_better": True,
		"description": "Share of keypoints within 0.1 x plate width of the reference.",
	},
	"mean_error_px": {
		"higher_is_better": False,
		"description": "Mean distance in pixels; a missing point counts as the image diagonal (90.5 px).",
	},
}
DIAGONAL = math.hypot(64, 64)


def check(pred, item, ctx):
	names = [k["name"] for k in pred["keypoints"]]
	if len(set(names)) != len(names):
		raise Malformed("a keypoint name appears twice")
	unknown = set(names) - set(item.input["names"])
	if unknown:
		raise Malformed(f"unknown keypoint names {sorted(unknown)}")
	if not all(math.isfinite(k["x"]) and math.isfinite(k["y"]) for k in pred["keypoints"]):
		raise Malformed("non-finite coordinate")
	return pred


def item_stats(pred, item, ctx):
	ref = item.reference["keypoints"]
	got = {} if pred is None else {k["name"]: (k["x"], k["y"]) for k in pred["keypoints"]}
	p = [got.get(r["name"]) for r in ref]
	r = [(k["x"], k["y"]) for k in ref]
	errors = [
		DIAGONAL if q is None else math.hypot(q[0] - t[0], q[1] - t[1]) for q, t in zip(p, r, strict=False)
	]
	return {"pck": M.pck(p, r, 0.1 * item.reference["scale"]), "error": mean(errors)}


def aggregate(stats, items, ctx):
	return {"pck_10": mean([s["pck"] for s in stats]), "mean_error_px": mean([s["error"] for s in stats])}


def oracle(item, out_dir, ctx):
	return {"keypoints": item.reference["keypoints"]}


def examples(ctx):
	ref = [{"name": "datum-a", "x": 10.0, "y": 10.0}, {"name": "datum-b", "x": 40.0, "y": 10.0}]
	it = item(
		"x1", {"image": "x.png", "names": ["datum-a", "datum-b"]}, {"keypoints": ref, "scale": 40.0}
	)  # threshold 4 px
	return [
		example("exact points", "correct", [it], [{"keypoints": ref}], {"pck_10": 1.0, "mean_error_px": 0.0}),
		example(
			"one point 5 px off",
			"incorrect",
			[it],
			[
				{
					"keypoints": [
						{"name": "datum-a", "x": 13.0, "y": 14.0},
						{"name": "datum-b", "x": 41.0, "y": 10.0},
					]
				}
			],
			{"pck_10": 0.5, "mean_error_px": 3.0},
		),
		example(
			"unknown name",
			"malformed",
			[it],
			[{"keypoints": [{"name": "datum-z", "x": 1, "y": 1}]}],
			{"pck_10": 0.0, "mean_error_px": DIAGONAL},
		),
	]
