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

"""Edit success: red marks around the named part, few elsewhere, and the rest unchanged."""

import shutil

from foames_ai_tasks import media
from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"edit_success_rate": {
		"higher_is_better": True,
		"description": "Share of edits that pass all three checks (see README).",
	},
	"preservation_error": {
		"higher_is_better": False,
		"description": "Mean absolute change (0-255) of non-red pixels outside the target zone.",
	},
}
MARGIN = 4  # the target zone is the part's box grown by this many pixels
MIN_RED = 12
MIN_INSIDE = 0.8
MAX_CHANGE = 6.0


def is_red(p):
	return p[0] >= 180 and p[1] <= 90 and p[2] <= 90


def judge(out_img, in_img, box):
	x, y, w, h = box
	x0, y0, x1, y1 = x - MARGIN, y - MARGIN, x + w + MARGIN, y + h + MARGIN
	red_in = red_out = 0
	changes = []
	for py in range(in_img.height):
		for px in range(in_img.width):
			o = out_img.get(px, py)
			inside = x0 <= px < x1 and y0 <= py < y1
			if is_red(o):
				red_in += inside
				red_out += not inside
			elif not inside:
				i = in_img.get(px, py)
				changes.append(sum(abs(a - b) for a, b in zip(o, i, strict=False)) / 3)
	change = mean(changes)
	red = red_in + red_out
	ok = red_in >= MIN_RED and red_in / red >= MIN_INSIDE and change <= MAX_CHANGE if red else False
	return {"ok": 1.0 if ok else 0.0, "change": change}


def check(pred, item, ctx):
	try:
		img = media.read_png(ctx.resolve(pred["image"])).rgb()
	except (media.MediaError, OSError) as exc:
		raise Malformed(f"not a readable PNG: {exc}") from None
	if (img.width, img.height) != (64, 64):
		raise Malformed(f"output is {img.width} x {img.height}; the input is 64 x 64")
	pred = dict(pred)
	pred["_img"] = img
	return pred


def item_stats(pred, item, ctx):
	if pred is None:
		return {"ok": 0.0, "change": 255.0}
	src = media.read_png(ctx.media(item.input["image"])).rgb()
	return judge(pred["_img"], src, item.reference["box"])


def aggregate(stats, items, ctx):
	return {
		"edit_success_rate": mean([s["ok"] for s in stats]),
		"preservation_error": mean([s["change"] for s in stats]),
	}


def oracle(item, out_dir, ctx):
	dest = out_dir / "edited.png"
	shutil.copyfile(ctx.media(item.reference["example_edit"]), dest)
	return {"image": str(dest)}


def examples(ctx):
	from foames_ai_tasks import draw

	d = ctx.run_dir / "examples" / "image-text-to-image"
	d.mkdir(parents=True, exist_ok=True)
	src = media.Image.new(64, 64, 3, (60, 60, 60))
	draw.fill_rect(src, 10, 10, 12, 12, (40, 70, 200))
	draw.fill_rect(src, 40, 40, 12, 12, (40, 160, 60))
	media.write_png(d / "src.png", src)
	good = media.Image(64, 64, 3, bytearray(src.data))
	draw.rect_outline(good, 8, 8, 16, 16, (230, 30, 30))
	media.write_png(d / "good.png", good)
	wrong = media.Image(64, 64, 3, bytearray(src.data))
	draw.rect_outline(wrong, 38, 38, 16, 16, (230, 30, 30))  # boxes the other part
	media.write_png(d / "wrong.png", wrong)
	media.write_png(d / "tiny.png", media.Image.new(8, 8, 3, 0))
	it = item(
		"x1",
		{"image": str(d / "src.png"), "instruction": "Draw a red box around the washer."},
		{"box": [10, 10, 12, 12], "label": "washer"},
	)
	# wrong: 60 red pixels outside the zone change those pixels, but they are red, so they are
	# left out of the preservation error, which stays 0.
	return [
		example(
			"box around the named part",
			"correct",
			[it],
			[{"image": "examples/image-text-to-image/good.png"}],
			{"edit_success_rate": 1.0, "preservation_error": 0.0},
		),
		example(
			"box around the other part",
			"incorrect",
			[it],
			[{"image": "examples/image-text-to-image/wrong.png"}],
			{"edit_success_rate": 0.0, "preservation_error": 0.0},
		),
		example(
			"output of the wrong size",
			"malformed",
			[it],
			[{"image": "examples/image-text-to-image/tiny.png"}],
			{"edit_success_rate": 0.0, "preservation_error": 255.0},
		),
	]
