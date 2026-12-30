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

"""KID between generated and reference patches on a fixed texture feature map; the distance
between the two feature means as secondary."""

import math
import shutil

from foames_ai_tasks import media, scenes
from foames_ai_tasks import metrics as M
from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item

METRICS = {
	"kid": {
		"higher_is_better": False,
		"description": "Unbiased MMD^2 with a cubic polynomial kernel between generated and reference texture features.",
	},
	"feature_mean_distance": {
		"higher_is_better": False,
		"description": "Euclidean distance between the mean feature vectors of the two sets.",
	},
}
ORACLE = {"max": 0.0}
BOOTSTRAP = 200  # KID is quadratic in the set size; 200 resamples keep scoring quick


def _features(path):
	try:
		img = media.read_png(path)
	except (media.MediaError, OSError) as exc:
		raise Malformed(f"not a readable PNG: {exc}") from None
	if (img.width, img.height) != (32, 32):
		raise Malformed(f"image is {img.width} x {img.height}; expected 32 x 32")
	return scenes.texture_features(img.gray(), 32)


def check(pred, item, ctx):
	pred = dict(pred)
	pred["_f"] = _features(ctx.resolve(pred["image"]))
	return pred


def item_stats(pred, item, ctx):
	key = ("uig-ref", item.reference["image"])
	if key not in ctx.cache:
		ctx.cache[key] = _features(ctx.media(item.reference["image"]))
	gen = scenes.texture_features([0.0] * 1024, 32) if pred is None else pred["_f"]  # failed: black patch
	return {"gen": gen, "ref": ctx.cache[key]}


def aggregate(stats, items, ctx):
	gen = [s["gen"] for s in stats]
	ref = [s["ref"] for s in stats]
	if len(stats) < 2:
		return {"kid": None, "feature_mean_distance": None}
	mg = [sum(c) / len(gen) for c in zip(*gen, strict=False)]
	mr = [sum(c) / len(ref) for c in zip(*ref, strict=False)]
	return {"kid": M.kid(gen, ref), "feature_mean_distance": math.dist(mg, mr)}


def oracle(item, out_dir, ctx):
	dest = out_dir / "sample.png"
	shutil.copyfile(ctx.media(item.reference["image"]), dest)
	return {"image": str(dest)}


def examples(ctx):
	from foames_ai_tasks.synth import Rng

	d = ctx.run_dir / "examples" / "unconditional-image-generation"
	d.mkdir(parents=True, exist_ok=True)
	rng = Rng(5)
	items, same, flat = [], [], []
	for k, kind in enumerate(scenes.FINISHES):
		media.write_png(d / f"ref{k}.png", scenes.finish(rng, kind))
		media.write_png(d / f"flat{k}.png", media.Image.new(32, 32, 1, 100 + 10 * k))
		items.append(
			item(
				f"x{k}",
				{"sample_id": f"x{k}", "width": 32, "height": 32},
				{"image": str(d / f"ref{k}.png"), "finish": kind},
			)
		)
		same.append({"image": f"examples/unconditional-image-generation/ref{k}.png"})
		flat.append({"image": f"examples/unconditional-image-generation/flat{k}.png"})
	media.write_png(d / "big.png", media.Image.new(64, 64, 1, 0))

	def feats(paths):
		return [scenes.texture_features(media.read_png(d / p).gray(), 32) for p in paths]

	ref_f = feats([f"ref{k}.png" for k in range(4)])
	flat_f = feats([f"flat{k}.png" for k in range(4)])
	black = [scenes.texture_features([0.0] * 1024, 32)] * 4
	return [
		example("the reference patches themselves", "correct", items, same, {"kid": M.kid(ref_f, ref_f)}),
		example("flat grey patches", "incorrect", items, flat, {"kid": M.kid(flat_f, ref_f)}),
		example(
			"wrong size",
			"malformed",
			items,
			[{"image": "examples/unconditional-image-generation/big.png"}] * 4,
			{"kid": M.kid(black, ref_f)},
			expect_rejected=4,
		),
	]
