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

"""Simple parts shown as top, front and side depth views, with surface points as the target."""

from foames_ai_tasks import solids
from foames_ai_tasks.synth import Rng


def part(rng):
	kind = rng.choice(["block-bore", "spacer", "block-boss", "step"])
	if kind == "block-bore":
		sx, sy = rng.randint(24, 56), rng.randint(20, 50)
		return [
			{
				"kind": "box",
				"c": [0, 0],
				"z0": 0,
				"size": [sx, sy, rng.randint(8, 30)],
				"bore": rng.randint(6, min(sx, sy) // 2),
			}
		]
	if kind == "spacer":
		d = rng.randint(20, 56)
		return [
			{
				"kind": "cyl",
				"c": [0, 0],
				"z0": 0,
				"d": d,
				"h": rng.randint(6, 36),
				"bore": rng.randint(6, d // 2),
			}
		]
	if kind == "block-boss":
		sx, sy, sz = rng.randint(30, 56), rng.randint(30, 56), rng.randint(6, 16)
		return [
			{"kind": "box", "c": [0, 0], "z0": 0, "size": [sx, sy, sz]},
			{
				"kind": "cyl",
				"c": [0, 0],
				"z0": sz,
				"d": rng.randint(10, min(sx, sy) - 6),
				"h": rng.randint(6, 24),
			},
		]
	sx, sy, sz = rng.randint(36, 56), rng.randint(20, 44), rng.randint(6, 16)
	w = rng.randint(12, sx - 12)
	return [
		{"kind": "box", "c": [0, 0], "z0": 0, "size": [sx, sy, sz]},
		{"kind": "box", "c": [-sx / 2 + w / 2, 0], "z0": sz, "size": [w, sy, rng.randint(6, 20)]},
	]


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	for s, n in (("dev", 16), ("test", 24)):
		for k in range(1, n + 1):
			p = part(rng)
			views = solids.depth_views(p)
			iid = f"i3d-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": f"part-{s}-{k:03d}",
					"input": {name: ctx.png(f"media/{iid}-{name}.png", img) for name, img in views.items()},
					"reference": {
						"points": ctx.points(f"reference-points/{iid}.xyz", solids.part_points(p, step=2.5))
					},
				}
			)
	return rows
