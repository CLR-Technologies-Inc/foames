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

"""Bench photos with two parts and an instruction to box one of them in red."""

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.media import Image
from foames_ai_tasks.synth import Rng

SIZE = 64
SAFE_COLORS = ["gray", "blue", "green", "yellow"]  # no red in the input, so red marks are the edit
RED = (230, 30, 30)


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	for s, n in (("dev", 30), ("test", 45)):
		k = 0
		while k < n:
			bg = tuple(rng.randint(40, 90) for _ in range(3))
			img = Image.new(SIZE, SIZE, 3, bg)
			kinds = rng.sample(scenes.PART_TYPES, 2)
			objects = scenes.place_parts(rng, img, kinds, bg, SAFE_COLORS, size_range=(7, 10))
			if len(objects) < 2:
				continue
			k += 1
			draw.add_noise(img, rng, 4)
			target = rng.choice(objects)
			x, y, w, h = target["box"]
			edited = Image(img.width, img.height, 3, bytearray(img.data))
			draw.rect_outline(edited, int(x) - 2, int(y) - 2, int(w) + 4, int(h) + 4, RED)
			iid = f"iti-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": f"bench-{s}-{k:03d}",
					"input": {
						"image": ctx.png(f"media/{iid}.png", img),
						"instruction": f"Draw a red box around the {target['label']}. Change nothing else.",
					},
					"reference": {
						"box": target["box"],
						"label": target["label"],
						"example_edit": ctx.png(f"reference-edits/{iid}.png", edited),
					},
				}
			)
	return rows
