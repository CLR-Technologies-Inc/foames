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

"""Fixture plates with four marked datum points, at random position, size and rotation."""

import math

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.media import Image
from foames_ai_tasks.synth import Rng, r4

SIZE = 64
NAMES = ["datum-a", "datum-b", "datum-c", "datum-d"]
# plate-frame positions (unit square, centre 0,0) of the datum features
LOCAL = {"datum-a": (-0.38, -0.3), "datum-b": (0.38, -0.3), "datum-c": (0.38, 0.3), "datum-d": (-0.38, 0.3)}


def _marker(img, name, x, y, r):
	ink = (20, 20, 20)
	if name == "datum-a":
		draw.fill_circle(img, x, y, r, ink)
	elif name == "datum-b":
		draw.cross(img, round(x), round(y), round(r + 1), ink)
	elif name == "datum-c":
		draw.fill_rect(img, round(x - r), round(y - r), round(2 * r) + 1, round(2 * r) + 1, ink)
	else:
		draw.fill_circle(img, x, y, r + 0.5, ink)
		draw.fill_circle(img, x, y, max(0.6, r - 1.2), (200, 200, 205))


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	for s, n in (("dev", 30), ("test", 45)):
		for k in range(1, n + 1):
			bg = tuple(rng.randint(30, 80) for _ in range(3))
			img = Image.new(SIZE, SIZE, 3, bg)
			w = rng.uniform(34, 50)
			h = w * 0.7
			cx, cy = SIZE / 2 + rng.uniform(-5, 5), SIZE / 2 + rng.uniform(-5, 5)
			ang = rng.uniform(-0.5, 0.5)
			c, si = math.cos(ang), math.sin(ang)

			def to_img(u, v):
				return cx + u * w * c - v * h * si, cy + u * w * si + v * h * c

			corners = [to_img(u, v) for u, v in ((-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5))]
			scenes.fill_polygon(img, corners, (200, 200, 205))
			points = []
			for name in NAMES:
				x, y = to_img(*LOCAL[name])
				_marker(img, name, x, y, max(1.5, w / 22))
				points.append({"name": name, "x": r4(x), "y": r4(y)})
			draw.add_noise(img, rng, 6)
			iid = f"kp-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": f"fixture-{s}-{k:03d}",
					"input": {"image": ctx.png(f"media/{iid}.png", img), "names": list(NAMES)},
					"reference": {"keypoints": points, "scale": r4(w)},
				}
			)
	return rows
