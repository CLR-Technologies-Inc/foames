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

"""Still photos of a conveyor carrying parts, with chevrons on the belt that show its direction,
and a reference clip of the belt running."""

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.media import Image
from foames_ai_tasks.synth import Rng

FRAMES = 8
STEP = 3  # px per frame


def conveyor(parts, direction, offset):
	img = Image.new(64, 64, 3, (205, 205, 200))
	draw.fill_rect(img, 0, 22, 64, 22, (60, 60, 64))  # belt
	draw.fill_rect(img, 0, 20, 64, 2, (150, 150, 155))  # rails
	draw.fill_rect(img, 0, 44, 64, 2, (150, 150, 155))
	sign = 1 if direction == "right" else -1
	for k in range(5):  # five chevrons, 14 px apart, wrapping every 70 px
		x = (k * 14 + sign * offset) % 70 - 3
		for t in range(6):  # chevron pointing in the belt direction
			draw.fill_rect(img, x + sign * t, 27 + t, 2, 1, (230, 200, 40))
			draw.fill_rect(img, x + sign * t, 38 - t, 2, 1, (230, 200, 40))
	for kind, colour, x in parts:  # parts stay inside the frame for the whole clip
		scenes.draw_part(img, kind, x + sign * offset, 33, 7, 0.2, scenes.COLORS[colour], (60, 60, 64))
	return img


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	for s, n in (("dev", 8), ("test", 24)):
		for k in range(1, n + 1):
			direction = rng.choice(["left", "right"])
			count = rng.randint(1, 2)
			lo = 9 if direction == "right" else 9 + STEP * (FRAMES - 1)
			xs = [lo + rng.randint(0, 6)] + ([lo + 18 + rng.randint(0, 6)] if count == 2 else [])
			parts = [
				(rng.choice(scenes.PART_TYPES), rng.choice(["blue", "green", "yellow", "orange"]), x)
				for x in xs
			]
			iid = f"i2v-{s}-{k:03d}"
			frames = [conveyor(parts, direction, f * STEP) for f in range(FRAMES)]
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": f"conveyor-{s}-{k:03d}",
					"input": {"image": ctx.png(f"inputs/{iid}.png", frames[0])},
					"reference": {
						"direction": direction,
						"parts": len(parts),
						"example_clip": ctx.frames(f"reference-clips/{iid}", frames, 4.0),
					},
				}
			)
	return rows
