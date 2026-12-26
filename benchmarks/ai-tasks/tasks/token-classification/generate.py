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

"""Notes with entities; templates are split by group so test sentence forms are unseen."""

from foames_ai_tasks.synth import Rng

TEMPLATES = [
	"Replaced the seal on {MACHINE} on {DATE} after leaks on {PART}",
	"{PART} scrapped at {MACHINE} due to porosity",
	"Moved {PART} production from {MACHINE} to {MACHINE} starting {DATE}",
	"Inspection of {PART} lot found burrs ; machine {MACHINE}",
	"PM due on {MACHINE} by {DATE}",
	"Changeover on {MACHINE} to run {PART}",
	"First article for {PART} approved on {DATE}",
	"{MACHINE} down since {DATE} waiting for spindle",
	"Rework {PART} from {MACHINE} before {DATE}",
	"Order of {PART} brackets delayed until {DATE}",
	"Check torque on {PART} fixture at {MACHINE}",
	"Trial run of {PART} on {MACHINE} passed",
]
MONTHS = [
	"January",
	"February",
	"March",
	"April",
	"May",
	"June",
	"July",
	"August",
	"September",
	"October",
	"November",
	"December",
]


def _entity(rng, kind):
	if kind == "PART":
		return rng.choice(
			[
				[f"PN-{rng.randint(1000, 9899)}-{rng.choice('ABCDE')}"],
				["part", f"{rng.randint(100, 999)}-{rng.randint(10, 99)}"],
			]
		)
	if kind == "MACHINE":
		k = rng.choice(["CNC", "PRESS", "MOLD", "WELD"])
		return rng.choice([[f"{k}-{rng.randint(1, 24):02d}"], [k.lower(), str(rng.randint(1, 24))]])
	day = rng.randint(1, 28)
	month = rng.randint(1, 12)
	return rng.choice(
		[
			[f"2026-{month:02d}-{day:02d}"],
			[str(day), MONTHS[month - 1]],
			[MONTHS[month - 1], str(day)],
			[f"{month:02d}/{day:02d}"],
		]
	)


def generate(seed, ctx):
	rng = Rng(seed)
	idx = rng.shuffle(list(range(len(TEMPLATES))))
	test_t = set(idx[:7])
	rows = []
	counts = {"dev": 0, "test": 0}
	for t, template in enumerate(TEMPLATES):
		split = "test" if t in test_t else "dev"
		n = 90 // 7 + (1 if t in sorted(test_t)[: 90 % 7] else 0) if split == "test" else 60 // 5
		for _ in range(n):
			tokens, tags = [], []
			for word in template.split():
				if word.startswith("{") and word.endswith("}"):
					kind = word[1:-1]
					ent = _entity(rng, kind)
					tokens += ent
					tags += [f"B-{kind}"] + [f"I-{kind}"] * (len(ent) - 1)
				else:
					tokens.append(word)
					tags.append("O")
			counts[split] += 1
			rows.append(
				{
					"id": f"tk-{split}-{counts[split]:03d}",
					"split": split,
					"group": f"template-{t:02d}",
					"input": {"tokens": tokens},
					"reference": {"tags": tags},
				}
			)
	return rows
