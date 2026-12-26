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

"""Work-instruction sentences to be read aloud. Components are split by group."""

from foames_ai_tasks import corpora as C
from foames_ai_tasks.synth import Rng

SAFETY = [
	"Lock out the {machine} before you open the guard over the {component}.",
	"Wear eye protection when you {action} the {component}.",
	"Check that the {machine} has stopped before you touch the {component}.",
]


def generate(seed, ctx):
	rng = Rng(seed)
	docs = C.passages()
	comps = rng.shuffle(list(range(len(C.COMPONENTS))))
	test_comps = set(comps[:6])
	rows = []
	counts = {"dev": 0, "test": 0}
	want = {"dev": 20, "test": 30}
	seen = set()
	for d in rng.shuffle(docs):
		s = "test" if d["component"] in test_comps else "dev"
		if counts[s] >= want[s]:
			continue
		counts[s] += 1
		component, action, machine = (
			C.COMPONENTS[d["component"]][0],
			C.ACTIONS[d["action"]][0],
			C.MACHINES[d["machine"]],
		)
		if rng.random() < 0.3:
			text = rng.choice(SAFETY).format(machine=machine, action=action, component=component)
		else:
			text = d["text"].split(". ")[0] + "."
		if text in seen:  # a sentence appears once in the whole dataset
			counts[s] -= 1
			continue
		seen.add(text)
		rows.append(
			{
				"id": f"tts-{s}-{counts[s]:03d}",
				"split": s,
				"group": component,
				"input": {"text": text},
				"reference": {"text": text},
			}
		)
		if counts["dev"] >= want["dev"] and counts["test"] >= want["test"]:
			break
	return rows
