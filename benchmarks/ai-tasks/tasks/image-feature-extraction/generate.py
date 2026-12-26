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

"""Defect photos in six visual families; queries search a gallery for the same family."""

import math

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.synth import Rng

SIZE = 40
FAMILIES = ["scratch-horizontal", "scratch-vertical", "pit-small", "pit-cluster", "stain-light", "stain-dark"]


def defect_image(rng, family):
	img = scenes.surface(rng, SIZE, base=rng.randint(135, 170))
	d = img.data
	if family.startswith("scratch"):
		ang = rng.uniform(-0.3, 0.3) + (0 if family.endswith("horizontal") else math.pi / 2)
		cx, cy, length = rng.uniform(14, 26), rng.uniform(14, 26), rng.uniform(14, 24)
		for t in range(int(length * 2)):
			x = int(cx + math.cos(ang) * (t / 2 - length / 2))
			y = int(cy + math.sin(ang) * (t / 2 - length / 2))
			if 0 <= x < SIZE and 0 <= y < SIZE:
				d[y * SIZE + x] = 60
	elif family.startswith("pit"):
		spots = [(rng.uniform(8, 32), rng.uniform(8, 32), rng.uniform(2, 3))] if family == "pit-small" else []
		if family == "pit-cluster":
			cx, cy = rng.uniform(12, 28), rng.uniform(12, 28)
			spots = [
				(cx + rng.uniform(-6, 6), cy + rng.uniform(-6, 6), rng.uniform(1.2, 2))
				for _ in range(rng.randint(4, 7))
			]
		for x, y, r in spots:
			draw.fill_circle(img, x, y, r, 45)
	else:
		cx, cy, rx, ry = rng.uniform(12, 28), rng.uniform(12, 28), rng.uniform(5, 10), rng.uniform(4, 8)
		shade = rng.randint(110, 125) if family == "stain-light" else rng.randint(70, 85)
		for y in range(SIZE):
			for x in range(SIZE):
				if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1:
					d[y * SIZE + x] = shade
	draw.add_noise(img, rng, 5)
	return img


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	for s, n_queries in (("dev", 24), ("test", 36)):
		gallery = []
		for f in FAMILIES:
			for j in range(6):
				gid = f"{s}-g-{f}-{j}"
				gallery.append(
					{"id": gid, "image": ctx.png(f"media/{gid}.png", defect_image(rng, f)), "family": f}
				)
		order = rng.shuffle(gallery)
		for k in range(1, n_queries + 1):
			fam = FAMILIES[(k - 1) % len(FAMILIES)]
			iid = f"ife-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": f"gallery-{s}",
					"input": {
						"query": ctx.png(f"media/{iid}.png", defect_image(rng, fam)),
						"gallery": [{"id": g["id"], "image": g["image"]} for g in order],
					},
					"reference": {"relevant": [g["id"] for g in order if g["family"] == fam], "family": fam},
				}
			)
	return rows
