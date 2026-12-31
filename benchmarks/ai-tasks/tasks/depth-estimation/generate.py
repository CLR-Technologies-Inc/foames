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

"""Top-down photos of a bulk-material bin under a camera ring light, with per-pixel depth."""

import math

from foames_ai_tasks.media import Image
from foames_ai_tasks.synth import Rng, r4

SIZE = 32
CAMERA_M = 1.2  # camera height above the bin floor
RIM_M = 0.6  # bin wall height
CELL_M = 0.02  # floor distance covered by one pixel


def scene(rng):
	level = rng.uniform(0.05, 0.45)
	bumps = [
		(rng.uniform(4, 28), rng.uniform(4, 28), rng.uniform(3, 9), rng.uniform(-0.08, 0.2))
		for _ in range(rng.randint(1, 3))
	]
	height = []
	for y in range(SIZE):
		for x in range(SIZE):
			if x < 2 or y < 2 or x >= SIZE - 2 or y >= SIZE - 2:
				h = RIM_M
			else:
				h = level + sum(
					a * math.exp(-((x - bx) ** 2 + (y - by) ** 2) / (2 * s * s)) for bx, by, s, a in bumps
				)
				h = max(0.0, min(RIM_M - 0.02, h))
			height.append(h)
	depth = [CAMERA_M - h for h in height]
	img = Image.new(SIZE, SIZE, 1, 0)
	grain = [rng.uniform(0.9, 1.1) for _ in range(SIZE * SIZE)]
	for y in range(SIZE):
		for x in range(SIZE):
			i = y * SIZE + x
			# surface normal from height differences; light comes from the camera ring
			hx = (height[y * SIZE + min(SIZE - 1, x + 1)] - height[y * SIZE + max(0, x - 1)]) / (2 * CELL_M)
			hy = (height[min(SIZE - 1, y + 1) * SIZE + x] - height[max(0, y - 1) * SIZE + x]) / (2 * CELL_M)
			shade = 1 / math.sqrt(1 + hx * hx + hy * hy)
			falloff = (0.6 / depth[i]) ** 2
			v = 210 * shade * falloff * grain[i] * (0.8 if height[i] == RIM_M else 1.0)
			img.data[i] = max(0, min(255, int(v)))
	return img, [[r4(depth[y * SIZE + x]) for x in range(SIZE)] for y in range(SIZE)], level


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	for s, n in (("dev", 30), ("test", 45)):
		for k in range(1, n + 1):
			img, depth, level = scene(rng)
			iid = f"de-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": f"bin-{s}-{k:03d}",
					"input": {"image": ctx.png(f"media/{iid}.png", img), "camera_height_m": CAMERA_M},
					"reference": {"depth": depth},
					"meta": {"fill_level_m": r4(level)},
				}
			)
	return rows
