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

"""Work-instruction illustration prompts with a reference drawing of each."""

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.media import Image
from foames_ai_tasks.synth import Rng

COLOURS = ["blue", "green", "yellow", "orange", "gray"]
POSITIONS = {"left": (18, 32), "right": (46, 32), "top": (32, 18), "bottom": (32, 46), "centre": (32, 32)}


def illustration(rng, part, colour, position, arrow=True):
	img = Image.new(64, 64, 3, (235, 235, 235))
	draw.fill_rect(img, 6, 6, 52, 52, (170, 170, 175))  # fixture plate
	cx, cy = POSITIONS[position]
	scenes.draw_part(img, part, cx, cy, 8, 0.3, scenes.COLORS[colour], (170, 170, 175))
	if arrow:
		sx, sy = (cx + 18, cy + 18) if cx < 50 and cy < 50 else (cx - 18, cy - 18)
		sx, sy = max(1, min(62, sx)), max(1, min(62, sy))
		draw.line(img, sx, sy, cx + (4 if sx > cx else -4), cy + (4 if sy > cy else -4), (220, 30, 30))
		draw.fill_circle(img, cx + (5 if sx > cx else -5), cy + (5 if sy > cy else -5), 2, (220, 30, 30))
	return img


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	seen = set()
	for s, n in (("dev", 16), ("test", 24)):
		for k in range(1, n + 1):
			while True:  # each part, colour and place combination is used once
				part, colour, position = (
					rng.choice(scenes.PART_TYPES),
					rng.choice(COLOURS),
					rng.choice(sorted(POSITIONS)),
				)
				if (part, colour, position) not in seen:
					seen.add((part, colour, position))
					break
			prompt = (
				f"Work instruction illustration: a {colour} {part} on a grey fixture plate, placed at the {position} of the plate, "
				f"with a red arrow pointing at the {part}. Plain light background, no text."
			)
			iid = f"t2i-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": f"instruction-{s}-{k:03d}",
					"input": {"prompt": prompt},
					"reference": {
						"part": part,
						"colour": colour,
						"position": position,
						"example_image": ctx.png(
							f"reference-images/{iid}.png", illustration(rng, part, colour, position)
						),
					},
				}
			)
	return rows
