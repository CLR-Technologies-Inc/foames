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

"""Rated primary (rubric_score, from blinded raters, also reported per output type);
automatic coverage of the log and note events in the report, and whether the red mark sits
on the defect."""

import shutil

from foames_ai_tasks import genkit, media
from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"rubric_score": {
		"higher_is_better": True,
		"description": "Mean rubric score (1-5) over all criteria from at least two blinded raters.",
	},
	"event_coverage": {
		"higher_is_better": True,
		"description": "Share of downtime events (log and spoken note) whose machine and number, and minutes or reason, appear in the report.",
	},
	"defect_marked_rate": {
		"higher_is_better": True,
		"description": "Share of images with at least 8 red pixels, at least 80 % of them within 6 px of the defect box.",
	},
}


def _red(px):
	r, g, b = px
	return r >= 170 and g <= 90 and b <= 90


def check(pred, item, ctx):
	pred = dict(pred)
	if not isinstance(pred.get("report"), str) or not pred["report"].strip():
		raise Malformed("report must be non-empty text")
	if len(pred["report"]) > 4000:
		raise Malformed("report is longer than 4000 characters")
	pred["_img"] = genkit.read_image(ctx.resolve(pred["marked_image"]), size=(64, 64))
	return pred


def _covered(text, machine, n, also):
	t = " ".join(text.lower().replace(",", " ").replace(".", " ").replace(":", " ").split())
	return f"{machine} {n}" in t and any(a.lower() in t for a in also)


def item_stats(pred, item, ctx):
	ref = item.reference
	events = [(e["machine"], e["n"], [e["minutes"], e["reason"]]) for e in ref["events"]]
	note = ref["note"]
	events.append((note["machine"], note["n"], [note.get("minutes") or note["reason"]]))
	if pred is None:
		return {"coverage": 0.0, "marked": 0.0}
	coverage = mean([1.0 if _covered(pred["report"], m, n, also) else 0.0 for m, n, also in events])
	img = pred["_img"].rgb()
	x, y, w, h = ref["defect_box"]
	red = inside = 0
	for py in range(img.height):
		for px in range(img.width):
			if _red(img.get(px, py)):
				red += 1
				if x - 6 <= px < x + w + 6 and y - 6 <= py < y + h + 6:
					inside += 1
	return {"coverage": coverage, "marked": 1.0 if red >= 8 and inside >= 0.8 * red else 0.0}


def aggregate(stats, items, ctx):
	return {
		"event_coverage": mean([s["coverage"] for s in stats]),
		"defect_marked_rate": mean([s["marked"] for s in stats]),
	}


def oracle(item, out_dir, ctx):
	dest = out_dir / "marked.png"
	shutil.copyfile(ctx.media(item.reference["example_image"]), dest)
	return {"report": item.reference["example_report"], "marked_image": str(dest)}


def examples(ctx):
	from foames_ai_tasks import draw

	d = ctx.run_dir / "examples" / "any-to-any"
	d.mkdir(parents=True, exist_ok=True)
	photo = media.Image.new(64, 64, 1, 150)
	media.write_png(d / "photo.png", photo)
	good = photo.rgb()
	draw.rect_outline(good, 17, 17, 14, 14, (220, 30, 30))
	media.write_png(d / "good.png", good)
	far = photo.rgb()
	draw.rect_outline(far, 45, 45, 14, 14, (220, 30, 30))
	media.write_png(d / "far.png", far)
	ref = {
		"events": [{"machine": "press", "n": "3", "minutes": "20", "reason": "jam", "time": "07:00"}],
		"note": {"machine": "oven", "n": "2", "reason": "drive fault"},
		"defect_box": [20.0, 20.0, 8.0, 8.0],
	}
	it = item(
		"x1",
		{
			"request": "r",
			"downtime_log": "07:00 press 3 down 20 min jam",
			"photo": str(d / "photo.png"),
			"voice_note": "n.wav",
		},
		ref,
	)
	full = "Press 3 was down 20 minutes for a jam. Oven 2 had a drive fault."
	return [
		example(
			"both events and a mark on the defect",
			"correct",
			[it],
			[{"report": full, "marked_image": "examples/any-to-any/good.png"}],
			{"event_coverage": 1.0, "defect_marked_rate": 1.0},
		),
		example(
			"note missed and mark in the wrong corner",
			"incorrect",
			[it],
			[{"report": "Press 3 was down 20 minutes.", "marked_image": "examples/any-to-any/far.png"}],
			{"event_coverage": 0.5, "defect_marked_rate": 0.0},
		),
		example(
			"empty report",
			"malformed",
			[it],
			[{"report": " ", "marked_image": "examples/any-to-any/good.png"}],
			{"event_coverage": 0.0, "defect_marked_rate": 0.0},
		),
	]
