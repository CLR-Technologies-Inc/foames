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

"""Inspection photos under uneven lighting, with the evenly lit photo as the target."""

import math

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.media import Image
from foames_ai_tasks.synth import Rng, split_by_group

SIZE = 48


def relight(rng, img):
	"""Side light, vignetting and a gamma shift, as from a misplaced or ageing lamp."""
	gx, gy = rng.uniform(-1, 1), rng.uniform(-1, 1)
	strength = rng.uniform(0.25, 0.55)
	vignette = rng.uniform(0.1, 0.35)
	gamma = rng.uniform(0.75, 1.35)
	out = Image.new(SIZE, SIZE, 1, 0)
	for y in range(SIZE):
		for x in range(SIZE):
			u, v = (x - SIZE / 2) / (SIZE / 2), (y - SIZE / 2) / (SIZE / 2)
			light = (1 + strength * (gx * u + gy * v)) * (1 - vignette * (u * u + v * v) / 2)
			val = 255 * ((img.data[y * SIZE + x] / 255) ** gamma) * light
			out.data[y * SIZE + x] = max(0, min(255, round(val)))
	return out


def generate(seed, ctx):
	rng = Rng(seed)
	lots = [f"LOT-{n:03d}" for n in range(1, 21)]
	split = split_by_group(lots, rng, test_fraction=0.6)
	rows = []
	for s, n in (("dev", 24), ("test", 36)):
		pool = [lot for lot in lots if split[lot] == s]
		for k in range(1, n + 1):
			clean = scenes.surface(rng, SIZE, base=150)
			for _ in range(rng.randint(0, 2)):
				scenes.add_defect(clean, rng, rng.choice(scenes.DEFECT_KINDS))
			draw.add_noise(clean, rng, 3)
			iid = f"i2i-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": rng.choice(pool),
					"input": {"image": ctx.png(f"media/{iid}.png", relight(rng, clean))},
					"reference": {
						"image": ctx.png(f"reference-images/{iid}.png", clean),
						"width": SIZE,
						"height": SIZE,
					},
				}
			)
	return rows
