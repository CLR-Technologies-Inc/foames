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

"""Mean SSIM over frames against the steady clip; mean absolute grey-level error as secondary."""

import shutil

from foames_ai_tasks import media
from foames_ai_tasks import metrics as M
from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"ssim": {
		"higher_is_better": True,
		"description": "SSIM (greyscale, 7 x 7 window) per frame against the steady clip, averaged over frames and clips.",
	},
	"mae_grey": {
		"higher_is_better": False,
		"description": "Mean absolute grey-level difference (0-255) from the steady clip.",
	},
}


def _frames(path):
	try:
		frames, _ = media.read_frames(path)
	except (media.MediaError, OSError, ValueError) as exc:
		raise Malformed(f"not a readable frame folder: {exc}") from None
	return frames


def check(pred, item, ctx):
	ref = item.reference
	frames = _frames(ctx.resolve(pred["video"]))
	if len(frames) != ref["frames"] or any(
		(f.width, f.height) != (ref["width"], ref["height"]) for f in frames
	):
		raise Malformed(f"expected {ref['frames']} frames of {ref['width']} x {ref['height']}")
	pred = dict(pred)
	pred["_grey"] = [f.gray() for f in frames]
	return pred


def item_stats(pred, item, ctx):
	ref = [f.gray() for f in _frames(ctx.media(item.reference["video"]))]
	w, h = item.reference["width"], item.reference["height"]
	got = [[0.0] * len(r) for r in ref] if pred is None else pred["_grey"]  # failed: black frames
	return {
		"ssim": mean([M.ssim(g, r, w, h) for g, r in zip(got, ref, strict=False)]),
		"mae": mean([M.mae(g, r) for g, r in zip(got, ref, strict=False)]),
	}


def aggregate(stats, items, ctx):
	return {"ssim": mean([s["ssim"] for s in stats]), "mae_grey": mean([s["mae"] for s in stats])}


def oracle(item, out_dir, ctx):
	dest = out_dir / "video"
	shutil.copytree(ctx.media(item.reference["video"]), dest, dirs_exist_ok=True)
	return {"video": str(dest)}


def examples(ctx):
	d = ctx.run_dir / "examples" / "video-to-video"
	w = h = 8
	ref = [
		media.Image(w, h, 1, bytearray((x * 29 + y * 13 + f * 7) % 200 for y in range(h) for x in range(w)))
		for f in range(2)
	]
	dark = [media.Image(w, h, 1, bytearray(max(0, v - 30) for v in im.data)) for im in ref]
	media.write_frames(d / "ref", ref, 4.0)
	media.write_frames(d / "dark", dark, 4.0)
	media.write_frames(d / "short", ref[:1], 4.0)
	it = item("x1", {"video": "v"}, {"video": str(d / "ref"), "frames": 2, "width": w, "height": h})
	g_ref = [im.gray() for im in ref]
	g_dark = [im.gray() for im in dark]
	want_dark = mean([M.ssim(a, b, w, h) for a, b in zip(g_dark, g_ref, strict=False)])
	want_black = mean([M.ssim([0.0] * 64, b, w, h) for b in g_ref])
	return [
		example(
			"steady copy",
			"correct",
			[it],
			[{"video": "examples/video-to-video/ref"}],
			{"ssim": 1.0, "mae_grey": 0.0},
		),
		example(
			"frames darkened",
			"incorrect",
			[it],
			[{"video": "examples/video-to-video/dark"}],
			{"ssim": want_dark, "mae_grey": mean([M.mae(a, b) for a, b in zip(g_dark, g_ref, strict=False)])},
		),
		example(
			"one frame missing",
			"malformed",
			[it],
			[{"video": "examples/video-to-video/short"}],
			{"ssim": want_black},
		),
	]
