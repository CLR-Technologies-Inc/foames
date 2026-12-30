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

"""Mean IoU over background and defect, accumulated over the split; defect IoU as secondary."""

import shutil

from foames_ai_tasks.taskkit import example, iou_counts, item, read_mask, write_mask

METRICS = {
	"mean_iou": {
		"higher_is_better": True,
		"description": "Mean of background IoU and defect IoU, each summed over the split.",
	},
	"defect_iou": {
		"higher_is_better": True,
		"description": "Defect pixels in both masks / defect pixels in either, over the split.",
	},
}


def check(pred, item, ctx):
	ref = item.reference
	pred = dict(pred)
	pred["_bits"] = read_mask(ctx.resolve(pred["mask"]), ref["width"], ref["height"])
	return pred


def item_stats(pred, item, ctx):
	ref = read_mask(ctx.media(item.reference["mask"]))
	return iou_counts(None if pred is None else pred["_bits"], ref)


def aggregate(stats, items, ctx):
	def iou(k):
		u = sum(s[f"u{k}"] for s in stats)
		return sum(s[f"i{k}"] for s in stats) / u if u else 1.0

	return {"mean_iou": (iou(0) + iou(1)) / 2, "defect_iou": iou(1)}


def oracle(item, out_dir, ctx):
	dest = out_dir / "mask.png"
	shutil.copyfile(ctx.media(item.reference["mask"]), dest)
	return {"mask": str(dest)}


def examples(ctx):
	d = ctx.run_dir / "examples" / "image-segmentation"
	d.mkdir(parents=True, exist_ok=True)
	w = h = 8
	ref_bits = [
		1 if (2 <= x < 6 and 2 <= y < 4) else 0 for y in range(h) for x in range(w)
	]  # 8 defect pixels
	half = [1 if (2 <= x < 6 and y == 2) else 0 for y in range(h) for x in range(w)]  # 4 of them
	ref = write_mask(d / "ref.png", ref_bits, w, h)
	write_mask(d / "half.png", half, w, h)
	write_mask(d / "wide.png", [0] * 80, 10, 8)
	it = item("x1", {"image": "x.png"}, {"mask": ref, "width": w, "height": h})
	# half: defect IoU 4/8; background: 56 true, predicted 60 -> inter 56, union 60.
	return [
		example(
			"exact mask",
			"correct",
			[it],
			[{"mask": "examples/image-segmentation/ref.png"}],
			{"mean_iou": 1.0, "defect_iou": 1.0},
		),
		example(
			"half the defect",
			"incorrect",
			[it],
			[{"mask": "examples/image-segmentation/half.png"}],
			{"mean_iou": (56 / 60 + 0.5) / 2, "defect_iou": 0.5},
		),
		example(
			"mask of the wrong size",
			"malformed",
			[it],
			[{"mask": "examples/image-segmentation/wide.png"}],
			{"defect_iou": 0.0, "mean_iou": (56 / 64) / 2},
		),
	]
