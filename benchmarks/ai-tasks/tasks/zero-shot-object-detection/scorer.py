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

"""COCO-style mAP@[.50:.95] over the queried part types; AP@.50 as the secondary metric."""

from foames_ai_tasks import metrics as M
from foames_ai_tasks.taskkit import check_detections, detection_metrics, example, item

METRICS = {
	"map_50_95": {
		"higher_is_better": True,
		"description": "Mean over IoU thresholds 0.50:0.05:0.95 and classes of 101-point AP.",
	},
	"ap_50": {"higher_is_better": True, "description": "Mean over classes of 101-point AP at IoU 0.50."},
}


def check(pred, item, ctx):
	return check_detections(pred, item.input["labels"])


def item_stats(pred, item, ctx):
	return M.coco_image_stats(None if pred is None else pred["detections"], item.reference["objects"])


def aggregate(stats, items, ctx):
	return detection_metrics(stats)


def oracle(item, out_dir, ctx):
	return {"detections": [dict(o, score=1.0) for o in item.reference["objects"]]}


def examples(ctx):
	labels = ["flange", "plate", "pulley"]
	a = item(
		"a",
		{"image": "a.png", "labels": labels},
		{
			"objects": [
				{"label": "flange", "box": [10, 10, 8, 8]},
				{"label": "plate", "box": [30, 30, 12, 10]},
			]
		},
	)
	b = item(
		"b", {"image": "b.png", "labels": labels}, {"objects": [{"label": "flange", "box": [40, 5, 6, 6]}]}
	)
	exact = [oracle(a, None, ctx), oracle(b, None, ctx)]
	# The plate box is shifted 2 px right: IoU = (10 x 10) / (12 x 10 + 12 x 10 - 100) = 100 / 140
	# = 0.714, so it hits at thresholds 0.50 to 0.70 (5 of 10). Flanges stay exact. mAP = (1 + 0.5) / 2.
	shifted = [
		{
			"detections": [
				{"label": "flange", "box": [10, 10, 8, 8], "score": 0.9},
				{"label": "plate", "box": [32, 30, 12, 10], "score": 0.8},
			]
		},
		exact[1],
	]
	return [
		example("exact boxes", "correct", [a, b], exact, {"map_50_95": 1.0, "ap_50": 1.0}),
		example("one box shifted", "incorrect", [a, b], shifted, {"map_50_95": 0.75, "ap_50": 1.0}),
		example(
			"unknown label, negative width",
			"malformed",
			[a, b],
			[
				{"detections": [{"label": "washer", "box": [1, 1, 2, 2], "score": 1}]},
				{"detections": [{"label": "flange", "box": [1, 1, -2, 2], "score": 1}]},
			],
			{"map_50_95": 0.0},
			expect_rejected=2,
		),
	]
