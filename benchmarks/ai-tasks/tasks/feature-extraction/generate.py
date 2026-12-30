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

"""Query pools over the work-instruction corpus. Components are split by group."""

from foames_ai_tasks import corpora as C
from foames_ai_tasks.synth import Rng

POOL = 30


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
			relevant = [d for d in docs if C.grade(d, ci, ai, mi) >= 2]
			same_comp = [d for d in docs if C.grade(d, ci, ai, mi) == 1]
			others = [d for d in docs if d["component"] != ci]
			pool = relevant + rng.sample(same_comp, 8) + rng.sample(others, POOL - len(relevant) - 8)
			rng.shuffle(pool)
			counts[split] += 1
			rows.append(
				{
					"id": f"fe-{split}-{counts[split]:03d}",
					"split": split,
					"group": C.COMPONENTS[ci][0],
					"input": {
						"query": C.query(rng, ci, ai, mi),
						"passages": [{"id": d["id"], "text": d["text"]} for d in pool],
					},
					"reference": {"relevant": sorted(d["id"] for d in relevant)},
				}
			)
	return rows
