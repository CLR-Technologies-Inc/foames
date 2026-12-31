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

"""Scanned work-instruction pages and search queries. Components are split by group."""

from foames_ai_tasks import corpora as C
from foames_ai_tasks import scenes
from foames_ai_tasks.synth import Rng


def wrap(text, width=32):
	lines, line = [], ""
	for word in text.upper().split():
		if line and len(line) + 1 + len(word) > width:
			lines.append(line)
			line = word
		else:
			line = f"{line} {word}".strip()
	return lines + ([line] if line else [])


def generate(seed, ctx):
	rng = Rng(seed)
	docs = C.passages()
	pages = {}

	def page(d):
		if d["id"] not in pages:
			lines = [f"WORK INSTRUCTION {d['id'].upper()}", "", *wrap(d["text"])]
			img = scenes.page_image(lines, width=200, height=12 + 10 * len(lines), rng=rng, noise=18)
			pages[d["id"]] = ctx.png(f"pages/{d['id']}.png", img)
		return pages[d["id"]]

	comps = rng.shuffle(list(range(len(C.COMPONENTS))))
	test_comps = set(comps[:6])
	rows = []
	counts = {"dev": 0, "test": 0}
	for ci in range(len(C.COMPONENTS)):
		split = "test" if ci in test_comps else "dev"
		for _ in range(8 if split == "test" else 5):
			ai = rng.randint(0, len(C.ACTIONS) - 1)
			mi = rng.randint(0, len(C.MACHINES) - 1)
			graded = {g: [d for d in docs if C.grade(d, ci, ai, mi) == g] for g in (0, 1, 2, 3)}
			pool = graded[3] + rng.sample(graded[2], 3) + rng.sample(graded[1], 6) + rng.sample(graded[0], 10)
			pool.sort(key=lambda d: d["id"])  # manual page order
			counts[split] += 1
			rows.append(
				{
					"id": f"vdr-{split}-{counts[split]:03d}",
					"split": split,
					"group": C.COMPONENTS[ci][0],
					"input": {
						"query": C.query(rng, ci, ai, mi),
						"pages": [{"id": d["id"], "image": page(d)} for d in pool],
					},
					"reference": {
						"grades": {
							d["id"]: C.grade(d, ci, ai, mi) for d in pool if C.grade(d, ci, ai, mi) > 0
						}
					},
				}
			)
	return rows
