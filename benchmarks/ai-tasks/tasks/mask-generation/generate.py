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

"""Parts on a tray with a point prompt on one part and that part's pixel mask."""

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.media import Image
from foames_ai_tasks.synth import Rng

SIZE = 48
PART_COLORS = ["gray", "orange", "blue", "green", "yellow", "red"]


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	trays = [f"TRAY-{n:02d}" for n in range(1, 76)]
	for s, n in (("dev", 30), ("test", 45)):
		for k in range(1, n + 1):
			bg = tuple(rng.randint(40, 90) for _ in range(3))
			img = Image.new(SIZE, SIZE, 3, bg)
			masks = []
			kinds = [rng.choice(scenes.PART_TYPES) for _ in range(rng.randint(2, 4))]
			scenes.place_parts(rng, img, kinds, bg, PART_COLORS, size_range=(6, 9), masks=masks)
			draw.add_noise(img, rng, 5)
			target = rng.randint(0, len(masks) - 1)
			on = [i for i, b in enumerate(masks[target]) if b]
			cx = sum(i % SIZE for i in on) / len(on)
			cy = sum(i // SIZE for i in on) / len(on)
			# the mask pixel nearest the centroid, so the point lies on the part
			p = min(on, key=lambda i: ((i % SIZE - cx) ** 2 + (i // SIZE - cy) ** 2, i))
			iid = f"mg-{s}-{k:03d}"
			ref = Image(SIZE, SIZE, 1, bytearray(255 if b else 0 for b in masks[target]))
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": trays.pop(0),
					"input": {"image": ctx.png(f"media/{iid}.png", img), "point": [p % SIZE, p // SIZE]},
					"reference": {
						"mask": ctx.png(f"reference-masks/{iid}.png", ref),
						"width": SIZE,
						"height": SIZE,
					},
				}
			)
	return rows
