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

"""Rated primary (rubric_score, from blinded raters); automatic first-frame SSIM against the
input photo and share of clips where the target footprint visibly changes."""

import shutil

from foames_ai_tasks import genkit, media
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"rubric_score": {
		"higher_is_better": True,
		"description": "Mean rubric score (1-5) from at least two blinded raters.",
	},
	"first_frame_ssim": {
		"higher_is_better": True,
		"description": "Mean SSIM (greyscale) of the first frame against the input photo.",
	},
	"target_change_rate": {
		"higher_is_better": True,
		"description": "Share of clips whose target footprint changes by at least 20 levels on average (largest colour channel) between the first and last frame.",
	},
}


def check(pred, item, ctx):
	pred = dict(pred)
	pred["_frames"] = genkit.read_clip(ctx.resolve(pred["video"]), size=(64, 64))
	return pred


def item_stats(pred, item, ctx):
	if pred is None:
		return {"ssim": 0.0, "changed": 0.0}
	still = media.read_png(ctx.media(item.input["image"]))
	frames = pred["_frames"]
	change = genkit.region_change(frames, tuple(item.reference["slot_box"]))
	return {"ssim": genkit.first_frame_ssim(frames, still), "changed": 1.0 if change >= 20 else 0.0}


def aggregate(stats, items, ctx):
	return {
		"first_frame_ssim": mean([s["ssim"] for s in stats]),
		"target_change_rate": mean([s["changed"] for s in stats]),
	}


def oracle(item, out_dir, ctx):
	dest = out_dir / "video"
	shutil.copytree(ctx.media(item.reference["example_clip"]), dest, dirs_exist_ok=True)
	return {"video": str(dest)}


def examples(ctx):
	d = ctx.run_dir / "examples" / "image-text-to-video"
	d.mkdir(parents=True, exist_ok=True)
	still = media.Image.new(64, 64, 1, 100)
	media.write_png(d / "still.png", still)
	done = media.Image.new(64, 64, 1, 100)
	for y in range(10, 24):
		for x in range(10, 26):
			done.set(x, y, 20)
	media.write_frames(d / "placed", [still, still, done, done], 4.0)
	media.write_frames(d / "unchanged", [still] * 4, 4.0)
	media.write_frames(d / "one-frame", [still], 4.0)
	it = item(
		"x1", {"image": str(d / "still.png"), "instruction": "fit the relay"}, {"slot_box": [10, 10, 16, 14]}
	)
	return [
		example(
			"component arrives on the footprint",
			"correct",
			[it],
			[{"video": "examples/image-text-to-video/placed"}],
			{"first_frame_ssim": 1.0, "target_change_rate": 1.0},
		),
		example(
			"nothing happens",
			"incorrect",
			[it],
			[{"video": "examples/image-text-to-video/unchanged"}],
			{"first_frame_ssim": 1.0, "target_change_rate": 0.0},
		),
		example(
			"single frame",
			"malformed",
			[it],
			[{"video": "examples/image-text-to-video/one-frame"}],
			{"first_frame_ssim": 0.0, "target_change_rate": 0.0},
		),
	]
