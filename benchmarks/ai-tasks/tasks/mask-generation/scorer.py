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

"""Mean over prompts of the part mask IoU; share of prompts with IoU of at least 0.5."""

import shutil

from foames_ai_tasks.taskkit import example, iou_counts, item, mean, read_mask, write_mask

METRICS = {
	"mean_iou": {
		"higher_is_better": True,
		"description": "Mean over prompts of IoU between the predicted and reference part mask.",
	},
	"iou_over_50": {
		"higher_is_better": True,
		"description": "Share of prompts whose mask IoU is at least 0.5.",
	},
}


def check(pred, item, ctx):
	ref = item.reference
	pred = dict(pred)
	pred["_bits"] = read_mask(ctx.resolve(pred["mask"]), ref["width"], ref["height"])
	return pred


def item_stats(pred, item, ctx):
	c = iou_counts(None if pred is None else pred["_bits"], read_mask(ctx.media(item.reference["mask"])))
	return {"iou": c["i1"] / c["u1"] if c["u1"] else 0.0}


def aggregate(stats, items, ctx):
	ious = [s["iou"] for s in stats]
	return {"mean_iou": mean(ious), "iou_over_50": mean([1.0 if v >= 0.5 else 0.0 for v in ious])}


def oracle(item, out_dir, ctx):
	dest = out_dir / "mask.png"
	shutil.copyfile(ctx.media(item.reference["mask"]), dest)
	return {"mask": str(dest)}


def examples(ctx):
	d = ctx.run_dir / "examples" / "mask-generation"
	d.mkdir(parents=True, exist_ok=True)
	w = h = 8
	ref = write_mask(
		d / "ref.png", [1 if (x < 4 and y < 4) else 0 for y in range(h) for x in range(w)], w, h
	)  # 16 px
	write_mask(
		d / "wider.png", [1 if (x < 6 and y < 4) else 0 for y in range(h) for x in range(w)], w, h
	)  # 24 px
	it = item("x1", {"image": "x.png", "point": [1, 1]}, {"mask": ref, "width": w, "height": h})
	return [
		example(
			"exact mask",
			"correct",
			[it],
			[{"mask": "examples/mask-generation/ref.png"}],
			{"mean_iou": 1.0, "iou_over_50": 1.0},
		),
		example(
			"mask spills onto the next part",
			"incorrect",
			[it],
			[{"mask": "examples/mask-generation/wider.png"}],
			{"mean_iou": 16 / 24, "iou_over_50": 1.0},
		),
		example(
			"mask file missing",
			"malformed",
			[it],
			[{"mask": "examples/mask-generation/none.png"}],
			{"mean_iou": 0.0},
		),
	]
