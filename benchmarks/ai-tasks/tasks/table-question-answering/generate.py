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

"""Production tables and computed answers. Each table belongs to one split."""

from foames_ai_tasks.synth import Rng

COLUMNS = ["machine", "shift", "good", "scrap", "downtime_min", "oee_pct"]
SHIFTS = ["day", "swing", "night"]


def _table(rng):
	machines = rng.sample([f"{k}-{n:02d}" for k in ("CNC", "PRESS", "MOLD") for n in range(1, 13)], 4)
	rows = []
	for m in machines:
		for s in SHIFTS:
			good = rng.randint(200, 1500)
			scrap = rng.randint(0, 80)
			down = rng.randint(0, 120)
			oee = round(min(99.0, max(20.0, 85 - down * 0.3 - scrap * 0.1 + rng.gauss(0, 4))), 1)
			rows.append([m, s, good, scrap, down, oee])
	return rows


def _questions(rng, rows):
	machines = sorted({r[0] for r in rows})
	m = rng.choice(machines)
	s = rng.choice(SHIFTS)
	row = next(r for r in rows if r[0] == m and r[1] == s)
	sub = [r for r in rows if r[1] == s]
	thr = rng.choice([30, 60, 90])
	return [
		(f"How many good parts did {m} make on the {s} shift?", row[2]),
		(f"What was the total scrap of {m} across all shifts?", sum(r[3] for r in rows if r[0] == m)),
		(f"Which machine had the most downtime on the {s} shift?", max(sub, key=lambda r: (r[4], r[0]))[0]),
		(
			f"How many machine-shifts had more than {thr} minutes of downtime?",
			sum(1 for r in rows if r[4] > thr),
		),
		(
			f"On which shift did {m} have its lowest OEE?",
			min((r for r in rows if r[0] == m), key=lambda r: (r[5], r[1]))[1],
		),
		(f"What was the OEE of {m} on the {s} shift, in percent?", row[5]),
		(f"What was the total good count of the {s} shift?", sum(r[2] for r in sub)),
	]


def generate(seed, ctx):
	rng = Rng(seed)
	rows_out = []
	counts = {"dev": 0, "test": 0}
	for t in range(32):
		split = "test" if t % 8 in (1, 3, 5, 6, 7) else "dev"
		table = _table(rng)
		qs = _questions(rng, table)
		for q, a in rng.sample(qs, 5):
			counts[split] += 1
			rows_out.append(
				{
					"id": f"tq-{split}-{counts[split]:03d}",
					"split": split,
					"group": f"table-{t:02d}",
					"input": {"columns": COLUMNS, "rows": table, "question": q},
					"reference": {"answer": a},
				}
			)
	return rows_out
