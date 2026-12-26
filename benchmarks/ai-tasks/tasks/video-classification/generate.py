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

"""Short clips of a conveyor cell in one of four states. Cells are split by group."""

from foames_ai_tasks import draw
from foames_ai_tasks.media import Image
from foames_ai_tasks.synth import Rng, split_by_group

STATES = ["idle", "jammed", "running", "stopped"]
WEIGHTS = [2, 1, 4, 1]
GREEN, AMBER, RED, OFF = (40, 200, 60), (230, 160, 30), (210, 40, 40), (60, 60, 60)


def clip(rng, state, n_frames=8, size=32):
	belt_speed = 2 if state in ("running", "idle") else 0
	part_speed = 3 if state == "running" else 0
	parts = []
	if state == "running":
		parts = [rng.randint(0, 10) + 14 * k for k in range(3)]
	elif state == "jammed":
		parts = [22, 25, 27, 29]
	elif state == "stopped" and rng.random() < 0.5:
		parts = [rng.randint(2, 24)]
	offset = rng.randint(0, 5)
	frames = []
	for f in range(n_frames):
		img = Image.new(size, size, 3, (150, 150, 155))
		draw.fill_rect(img, 0, 18, size, 8, (50, 50, 55))  # belt
		for x in range(-6, size + 6, 6):
			draw.fill_rect(img, x + (offset + belt_speed * f) % 6, 18, 1, 8, (90, 90, 95))
		draw.fill_rect(img, size - 3, 12, 3, 16, (110, 80, 60))  # end stop / chute
		for k, x0 in enumerate(parts):
			x = (x0 + part_speed * f) % (size + 6) - 3 if part_speed else x0
			y = 14 - (3 if state == "jammed" and k % 2 else 0)
			draw.fill_rect(img, x, y, 5, 5, (200, 120, 40))
		if state in ("running", "idle"):
			light = GREEN
		elif state == "jammed":
			light = AMBER if f % 2 == 0 else OFF
		else:
			light = RED
		draw.fill_rect(img, 2, 2, 5, 9, (30, 30, 30))
		draw.fill_rect(img, 3, 3, 3, 3, light)
		draw.add_noise(img, rng, 5)
		frames.append(img)
	return frames


def generate(seed, ctx):
	rng = Rng(seed)
	cells = [f"CELL-{n:02d}" for n in range(1, 17)]
	split = split_by_group(cells, rng, test_fraction=0.6)
	rows = []
	for s, n in (("dev", 32), ("test", 48)):
		pool = [c for c in cells if split[c] == s]
		for k in range(1, n + 1):
			state = STATES[k - 1] if k <= len(STATES) else rng.weighted(STATES, WEIGHTS)
			iid = f"vc-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": rng.choice(pool),
					"input": {
						"video": ctx.frames(f"media/{iid}", clip(rng, state), 4.0),
						"labels": list(STATES),
					},
					"reference": state,
				}
			)
	return rows
