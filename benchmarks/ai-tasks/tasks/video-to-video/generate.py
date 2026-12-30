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

"""Shaky line-camera clips (random camera jitter) with the steady clip as the target."""

from foames_ai_tasks import draw
from foames_ai_tasks.media import Image
from foames_ai_tasks.synth import Rng

OUT = 32
PAD = 4
FRAMES = 8


def crop(img, ox, oy):
	out = Image.new(OUT, OUT, 3, 0)
	for y in range(OUT):
		for x in range(OUT):
			out.set(x, y, img.get(x + ox, y + oy))
	return out


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	for s, n in (("dev", 16), ("test", 24)):
		for k in range(1, n + 1):
			size = OUT + 2 * PAD
			base = Image.new(size, size, 3, (120, 120, 125))
			for _ in range(40):
				draw.fill_rect(
					base,
					rng.randint(0, size - 3),
					rng.randint(0, size - 3),
					rng.randint(1, 4),
					rng.randint(1, 4),
					tuple(rng.randint(80, 170) for _ in range(3)),
				)
			draw.fill_rect(base, 0, 22, size, 8, (50, 50, 55))
			x0, speed = rng.uniform(2, 10), rng.uniform(1.5, 3)
			steady, shaky = [], []
			for f in range(FRAMES):
				frame = Image(base.width, base.height, 3, bytearray(base.data))
				draw.fill_rect(frame, int(x0 + speed * f), 17, 7, 5, (210, 120, 40))
				steady.append(crop(frame, PAD, PAD))
				shaky.append(crop(frame, PAD + rng.randint(-3, 3), PAD + rng.randint(-3, 3)))
			iid = f"v2v-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": f"camera-{s}-{k:03d}",
					"input": {"video": ctx.frames(f"media/{iid}", shaky, 4.0)},
					"reference": {
						"video": ctx.frames(f"reference-videos/{iid}", steady, 4.0),
						"frames": FRAMES,
						"width": OUT,
						"height": OUT,
					},
				}
			)
	return rows
