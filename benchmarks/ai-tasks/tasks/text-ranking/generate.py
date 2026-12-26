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

"""Rerank lists: 20 results in a keyword-overlap order. Components are split by group."""

from foames_ai_tasks import corpora as C
from foames_ai_tasks.synth import Rng


def _overlap(q, text):
	qs = set(q.lower().replace("?", "").replace(",", "").split())
	return len(qs & set(text.lower().replace(".", "").replace(",", "").split()))


def generate(seed, ctx):
	rng = Rng(seed)
	docs = C.passages()
	comps = list(range(len(C.COMPONENTS)))
	rng.shuffle(comps)
	test_comps = set(comps[:6])
	rows = []
	counts = {"dev": 0, "test": 0}
	for ci in sorted(comps):
		split = "test" if ci in test_comps else "dev"
		for _ in range(12 if split == "test" else 8):
			ai = rng.randint(0, len(C.ACTIONS) - 1)
			mi = rng.randint(0, len(C.MACHINES) - 1)
			q = C.query(rng, ci, ai, mi)
			graded = {g: [d for d in docs if C.grade(d, ci, ai, mi) == g] for g in (0, 1, 2, 3)}
			pool = graded[3] + rng.sample(graded[2], 3) + rng.sample(graded[1], 6) + rng.sample(graded[0], 10)
			# The keyword search's order: word overlap with the query, ties in random order.
			keyed = [(-_overlap(q, d["text"]), rng.random(), d) for d in pool]
			keyed.sort(key=lambda k: (k[0], k[1]))
			order = [k[2] for k in keyed]
			counts[split] += 1
			rows.append(
				{
					"id": f"tr-{split}-{counts[split]:03d}",
					"split": split,
					"group": C.COMPONENTS[ci][0],
					"input": {"query": q, "results": [{"id": d["id"], "text": d["text"]} for d in order]},
					"reference": {
						"grades": {
							d["id"]: C.grade(d, ci, ai, mi) for d in pool if C.grade(d, ci, ai, mi) > 0
						}
					},
				}
			)
	return rows
