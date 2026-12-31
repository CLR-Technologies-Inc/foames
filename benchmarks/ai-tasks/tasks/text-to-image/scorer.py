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

"""Rated primary (rubric_score, from blinded raters); automatic check that the named colour is
present in the image."""

import shutil

from foames_ai_tasks import genkit, scenes
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"rubric_score": {
		"higher_is_better": True,
		"description": "Mean rubric score (1-5) from at least two blinded raters.",
	},
	"colour_present_rate": {
		"higher_is_better": True,
		"description": "Share of images where at least 1 % of pixels are near the named part colour.",
	},
}


def check(pred, item, ctx):
	pred = dict(pred)
	pred["_img"] = genkit.read_image(ctx.resolve(pred["image"]))
	return pred


def item_stats(pred, item, ctx):
	if pred is None:
		return {"colour": 0.0}
	share = genkit.colour_share(pred["_img"], scenes.COLORS[item.reference["colour"]], tol=50)
	return {"colour": 1.0 if share >= 0.01 else 0.0}


def aggregate(stats, items, ctx):
	return {"colour_present_rate": mean([s["colour"] for s in stats])}


def oracle(item, out_dir, ctx):
	dest = out_dir / "image.png"
	shutil.copyfile(ctx.media(item.reference["example_image"]), dest)
	return {"image": str(dest)}


def examples(ctx):
	from foames_ai_tasks import media

	d = ctx.run_dir / "examples" / "text-to-image"
	d.mkdir(parents=True, exist_ok=True)
	blue = media.Image.new(32, 32, 3, (200, 200, 200))
	for y in range(10, 20):
		for x in range(10, 20):
			blue.set(x, y, scenes.COLORS["blue"])
	media.write_png(d / "blue.png", blue)
	media.write_png(d / "grey.png", media.Image.new(32, 32, 3, (200, 200, 200)))
	media.write_png(d / "tiny.png", media.Image.new(8, 8, 3, 0))
	it = item("x1", {"prompt": "a blue washer"}, {"part": "washer", "colour": "blue", "position": "centre"})
	return [
		example(
			"named colour present",
			"correct",
			[it],
			[{"image": "examples/text-to-image/blue.png"}],
			{"colour_present_rate": 1.0},
		),
		example(
			"no blue anywhere",
			"incorrect",
			[it],
			[{"image": "examples/text-to-image/grey.png"}],
			{"colour_present_rate": 0.0},
		),
		example(
			"image too small",
			"malformed",
			[it],
			[{"image": "examples/text-to-image/tiny.png"}],
			{"colour_present_rate": 0.0},
		),
	]
