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

"""Pick-and-place episodes: part, target circle and a keep-out zone at random positions."""

import importlib.util
import math
from pathlib import Path

from foames_ai_tasks.synth import Rng

_spec = importlib.util.spec_from_file_location("_fat_robot_sim", Path(__file__).with_name("sim.py"))
sim = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sim)


def episode(rng):
	while True:
		bx, by = rng.uniform(25, 60), rng.uniform(25, 60)
		box = [
			round(bx, 1),
			round(by, 1),
			round(bx + rng.uniform(10, 25), 1),
			round(by + rng.uniform(10, 25), 1),
		]
		pts = [[round(rng.uniform(5, 95), 1), round(rng.uniform(5, 95), 1)] for _ in range(3)]
		g, part, target = pts
		inside = any(box[0] - 6 <= p[0] <= box[2] + 6 and box[1] - 6 <= p[1] <= box[3] + 6 for p in pts)
		if inside or math.dist(part, target) < 20 or math.dist(g, part) < 10:
			continue
		cfg = {"gripper": g, "part": part, "target": target, "target_radius": 4.0, "keep_out": box}
		s = sim.Sim(cfg)
		while not s.done:
			s.step(sim.scripted(s.observe()))
		if s.outcome == "success":  # keep only episodes the scripted planner can solve
			return cfg


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	for s, n in (("dev", 20), ("test", 30)):
		for k in range(1, n + 1):
			rows.append(
				{
					"id": f"rob-{s}-{k:03d}",
					"split": s,
					"group": f"layout-{s}-{k:03d}",
					"input": episode(rng),
					"reference": {"solvable": True},
				}
			)
	return rows
