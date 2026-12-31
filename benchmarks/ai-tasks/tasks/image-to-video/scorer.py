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
input photo and share of clips with visible motion."""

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
	"motion_present_rate": {
		"higher_is_better": True,
		"description": "Share of clips whose mean frame-to-frame change is at least 0.5 grey levels.",
	},
}


def check(pred, item, ctx):
	pred = dict(pred)
	pred["_frames"] = genkit.read_clip(ctx.resolve(pred["video"]), size=(64, 64))
	return pred


def item_stats(pred, item, ctx):
	if pred is None:
		return {"ssim": 0.0, "moving": 0.0}
	still = media.read_png(ctx.media(item.input["image"]))
	frames = pred["_frames"]
	return {
		"ssim": genkit.first_frame_ssim(frames, still),
		"moving": 1.0 if genkit.motion(frames) >= 0.5 else 0.0,
	}


def aggregate(stats, items, ctx):
	return {
		"first_frame_ssim": mean([s["ssim"] for s in stats]),
		"motion_present_rate": mean([s["moving"] for s in stats]),
	}


def oracle(item, out_dir, ctx):
	dest = out_dir / "video"
	shutil.copytree(ctx.media(item.reference["example_clip"]), dest, dirs_exist_ok=True)
	return {"video": str(dest)}


def examples(ctx):
	d = ctx.run_dir / "examples" / "image-to-video"
	still = media.Image.new(64, 64, 1, 0)
	for y in range(64):
		for x in range(64):
			still.set(x, y, (x * 4) % 256)
	d.mkdir(parents=True, exist_ok=True)
	media.write_png(d / "still.png", still)
	shifted = []
	for s in range(4):
		f = media.Image.new(64, 64, 1, 0)
		for y in range(64):
			for x in range(64):
				f.set(x, y, ((x - s) * 4) % 256)
		shifted.append(f)
	media.write_frames(d / "moving", shifted, 4.0)
	media.write_frames(d / "still", [still] * 4, 4.0)
	media.write_frames(d / "small", [media.Image.new(32, 32, 1, 0)] * 4, 4.0)
	it = item("x1", {"image": str(d / "still.png")}, {"direction": "right"})
	return [
		example(
			"starts from the photo and moves",
			"correct",
			[it],
			[{"video": "examples/image-to-video/moving"}],
			{"first_frame_ssim": 1.0, "motion_present_rate": 1.0},
		),
		example(
			"photo repeated without motion",
			"incorrect",
			[it],
			[{"video": "examples/image-to-video/still"}],
			{"first_frame_ssim": 1.0, "motion_present_rate": 0.0},
		),
		example(
			"frames at the wrong size",
			"malformed",
			[it],
			[{"video": "examples/image-to-video/small"}],
			{"first_frame_ssim": 0.0, "motion_present_rate": 0.0},
		),
	]
