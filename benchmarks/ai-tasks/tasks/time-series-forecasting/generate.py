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

"""Daily throughput series. Dev forecasts end before any test forecast starts (split by time)."""

from foames_ai_tasks.synth import Rng

LENGTH = 140
HORIZON = 14
ORIGINS = {"dev": [70, 84], "test": [112, 126]}


def _series(rng):
	level = rng.uniform(200, 800)
	trend = rng.uniform(-0.8, 1.5)
	weekly = [1.0, 1.04, 1.06, 1.03, 0.97, rng.uniform(0.3, 0.7), rng.uniform(0.0, 0.3)]
	noise = rng.uniform(0.03, 0.10)
	first_weekday = rng.randint(0, 6)
	values = []
	for t in range(LENGTH):
		base = (level + trend * t) * weekly[(first_weekday + t) % 7]
		v = base * (1 + rng.gauss(0, noise))
		if rng.random() < 0.03:
			v *= rng.uniform(0.1, 0.6)  # a lost day: breakdown or material shortage
		values.append(max(0, round(v)))
	return values, first_weekday


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	for n in range(16):
		sid = f"LINE-{'ABCD'[n % 4]}-family-{n // 4 + 1}"
		values, first_weekday = _series(rng)
		for split, origins in ORIGINS.items():
			for origin in origins:
				rows.append(
					{
						"id": f"ts-{split}-{sid}-{origin}",
						"split": split,
						"group": sid,
						"input": {
							"series_id": sid,
							"history": values[:origin],
							"horizon": HORIZON,
							"frequency": "daily",
							"first_weekday": first_weekday,
						},
						"reference": {"actual": values[origin : origin + HORIZON]},
						"meta": {"time": origin, "time_end": origin + HORIZON - 1},
					}
				)
	return rows
