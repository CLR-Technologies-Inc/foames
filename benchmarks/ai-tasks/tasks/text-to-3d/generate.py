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

"""Fixture blocks and spacers described in words, with dimensions to check."""

from foames_ai_tasks import solids
from foames_ai_tasks.synth import Rng


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	for s, n in (("dev", 20), ("test", 30)):
		for k in range(1, n + 1):
			iid = f"t3d-{s}-{k:03d}"
			if rng.random() < 0.5:
				sx, sy, sz = rng.randint(30, 80), rng.randint(20, 60), rng.randint(10, 40)
				bore = rng.randint(4, max(5, min(sx, sy) // 2))
				prompt = (
					f"A rectangular fixture block {sx} mm long along X, {sy} mm wide along Y and {sz} mm tall along Z, "
					f"with a {bore} mm diameter through hole along Z at the centre of the top face."
				)
				dims = {"x": sx, "y": sy, "z": sz, "bore": bore}
				pts = solids.box_with_bore(sx, sy, sz, bore)
				shape = "block"
			else:
				d, h = rng.randint(16, 60), rng.randint(5, 40)
				bore = rng.randint(4, d // 2)
				prompt = f"A round spacer {d} mm in outside diameter and {h} mm tall along Z, with a {bore} mm diameter bore along its axis."
				dims = {"x": d, "y": d, "z": h, "bore": bore}
				pts = solids.cylinder_with_bore(d, h, bore)
				shape = "spacer"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": f"part-{s}-{k:03d}",
					"input": {"prompt": prompt, "units": "mm"},
					"reference": {
						"shape": shape,
						"dims": dims,
						"example_model": ctx.points(f"reference-models/{iid}.xyz", pts),
					},
				}
			)
	return rows
