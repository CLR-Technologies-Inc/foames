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

"""Molded parts with pass/fail. Resin lots are split by group (a lot's parts share moisture)."""

import math

from foames_ai_tasks.synth import Rng, r4


def _fail_probability(f):
	z = -3.2
	z += 0.9 * max(0.0, f["resin_moisture_pct"] - 0.18) * 10
	z += 0.04 * abs(f["barrel_temp_c"] - 235) ** 1.2 / 3
	z += 1.1 if f["hold_pressure_bar"] < 520 else 0.0
	z += 0.6 * max(0.0, 26 - f["cycle_time_s"])
	z += 0.8 if (f["cavity"] == 4 and f["mold_temp_c"] < 50) else 0.0
	z += 0.02 * max(0.0, f["ambient_humidity_pct"] - 60)
	return 1 / (1 + math.exp(-z))


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	counts = {"dev": 0, "test": 0}
	for lot in range(40):
		split = "test" if lot % 5 in (1, 3) else "dev"
		moisture = max(0.02, rng.gauss(0.15, 0.06))
		for _ in range(25):
			f = {
				"barrel_temp_c": r4(rng.gauss(235, 8)),
				"hold_pressure_bar": r4(rng.gauss(580, 45)),
				"cycle_time_s": r4(rng.gauss(28, 1.6)),
				"mold_temp_c": r4(rng.gauss(58, 7)),
				"ambient_humidity_pct": r4(rng.uniform(35, 80)),
				"resin_moisture_pct": r4(max(0.0, moisture + rng.gauss(0, 0.01))),
				"cavity": rng.randint(1, 4),
				"shift": rng.choice(["day", "swing", "night"]),
			}
			label = 1 if rng.random() < _fail_probability(f) else 0
			counts[split] += 1
			rows.append(
				{
					"id": f"tb-{split}-{counts[split]:04d}",
					"split": split,
					"group": f"lot-{lot:02d}",
					"input": {"features": f},
					"reference": {"fail": label},
				}
			)
	return rows
