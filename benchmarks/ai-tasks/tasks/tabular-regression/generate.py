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

"""Machining jobs and cycle times. Part numbers are split by group (repeat jobs share a part)."""

from foames_ai_tasks.synth import Rng, r4

MATERIAL = {"aluminum": 1.0, "brass": 1.1, "mild steel": 1.6, "stainless steel": 2.3, "titanium": 3.4}
MACHINE = {"3-axis": 1.15, "4-axis": 1.0, "5-axis": 0.85}


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	counts = {"dev": 0, "test": 0}
	for part in range(160):
		split = "test" if part % 8 in (2, 5, 7) else "dev"
		base = {
			"material": rng.choice(sorted(MATERIAL)),
			"features_count": rng.randint(3, 40),
			"tolerance_mm": rng.choice([0.005, 0.01, 0.02, 0.05, 0.1]),
			"stock_volume_cm3": r4(rng.uniform(20, 900)),
		}
		for _ in range(5):
			f = dict(
				base,
				tool_changes=rng.randint(1, 12),
				machine_class=rng.choice(sorted(MACHINE)),
				batch_size=rng.choice([1, 5, 10, 25, 50, 100]),
			)
			t = 40 + 9 * f["features_count"] + 0.35 * f["stock_volume_cm3"]
			t *= MATERIAL[f["material"]] * MACHINE[f["machine_class"]]
			t *= 1 + 0.6 * (0.02 / f["tolerance_mm"]) ** 0.5
			t += 14 * f["tool_changes"] + 900 / f["batch_size"]
			t *= 1 + rng.gauss(0, 0.06)
			counts[split] += 1
			rows.append(
				{
					"id": f"tr-{split}-{counts[split]:04d}",
					"split": split,
					"group": f"part-{part:03d}",
					"input": {"features": f},
					"reference": {"cycle_time_s": r4(t)},
				}
			)
	return rows
