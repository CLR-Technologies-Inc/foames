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

"""Circuit assemblies with some components left off, and questions about what is fitted."""

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.synth import Rng


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	for s, n in (("dev", 40), ("test", 60)):
		for k in range(1, n + 1):
			missing = set(rng.sample(scenes.COMPONENTS, rng.weighted([0, 1, 2], [3, 4, 2])))
			present = set(scenes.COMPONENTS) - missing
			img = scenes.assembly(rng, present)
			draw.add_noise(img, rng, 6)
			if rng.random() < 0.7:
				comp = (
					rng.choice(sorted(missing))
					if missing and rng.random() < 0.5
					else rng.choice(scenes.COMPONENTS)
				)
				q, a, kind = f"Is the {comp} fitted?", "yes" if comp in present else "no", "yes-no"
			else:
				q, a, kind = "How many components are missing?", str(len(missing)), "count"
			iid = f"vqa-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": f"board-{s}-{k:03d}",
					"input": {
						"image": ctx.png(f"media/{iid}.png", img),
						"question": q,
						"components": list(scenes.COMPONENTS),
					},
					"reference": {"answer": a, "kind": kind},
				}
			)
	return rows
