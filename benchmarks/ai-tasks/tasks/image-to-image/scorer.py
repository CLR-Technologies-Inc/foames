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

"""Mean SSIM against the evenly lit target; mean absolute grey-level error as secondary."""

import shutil

from foames_ai_tasks import media
from foames_ai_tasks import metrics as M
from foames_ai_tasks.taskkit import example, item, mean, read_gray

METRICS = {
	"ssim": {
		"higher_is_better": True,
		"description": "Mean SSIM (7 x 7 window, greyscale) against the target, averaged over photos.",
	},
	"mae_grey": {
		"higher_is_better": False,
		"description": "Mean absolute grey-level difference (0-255) from the target.",
	},
}


def check(pred, item, ctx):
	ref = item.reference
	pred = dict(pred)
	pred["_grey"] = read_gray(ctx.resolve(pred["image"]), ref["width"], ref["height"])
	return pred


def item_stats(pred, item, ctx):
	ref = read_gray(ctx.media(item.reference["image"]))
	w, h = item.reference["width"], item.reference["height"]
	got = [0.0] * len(ref) if pred is None else pred["_grey"]  # a failed item is scored as a black image
	return {"ssim": M.ssim(got, ref, w, h), "mae": M.mae(got, ref)}


def aggregate(stats, items, ctx):
	return {"ssim": mean([s["ssim"] for s in stats]), "mae_grey": mean([s["mae"] for s in stats])}


def oracle(item, out_dir, ctx):
	dest = out_dir / "image.png"
	shutil.copyfile(ctx.media(item.reference["image"]), dest)
	return {"image": str(dest)}


def examples(ctx):
	d = ctx.run_dir / "examples" / "image-to-image"
	d.mkdir(parents=True, exist_ok=True)
	w = h = 8
	ref = [float((x * 37 + y * 11) % 200) for y in range(h) for x in range(w)]
	media.write_png(d / "ref.png", media.Image(w, h, 1, bytearray(int(v) for v in ref)))
	media.write_png(d / "bright.png", media.Image(w, h, 1, bytearray(int(v) + 40 for v in ref)))
	media.write_png(d / "small.png", media.Image(4, 4, 1, bytearray(16)))
	it = item("x1", {"image": "x.png"}, {"image": str(d / "ref.png"), "width": w, "height": h})
	bright = [v + 40 for v in ref]
	return [
		example(
			"target copy",
			"correct",
			[it],
			[{"image": "examples/image-to-image/ref.png"}],
			{"ssim": 1.0, "mae_grey": 0.0},
		),
		example(
			"40 grey levels too bright",
			"incorrect",
			[it],
			[{"image": "examples/image-to-image/bright.png"}],
			{"ssim": M.ssim(bright, ref, w, h), "mae_grey": 40.0},
		),
		example(
			"wrong size",
			"malformed",
			[it],
			[{"image": "examples/image-to-image/small.png"}],
			{"ssim": M.ssim([0.0] * 64, ref, w, h), "mae_grey": mean(ref)},
		),
	]
