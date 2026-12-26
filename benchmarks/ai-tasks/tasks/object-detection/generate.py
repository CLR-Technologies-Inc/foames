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

"""Brushed-metal surfaces with zero to three scratches, pits and stains, boxed. Split by lot."""

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.synth import Rng, split_by_group


def generate(seed, ctx):
	rng = Rng(seed)
	lots = [f"LOT-{n:03d}" for n in range(1, 21)]
	split = split_by_group(lots, rng, test_fraction=0.6)
	rows = []
	for s, n in (("dev", 40), ("test", 60)):
		pool = [lot for lot in lots if split[lot] == s]
		for k in range(1, n + 1):
			img = scenes.surface(rng, 64, base=rng.randint(130, 175))
			truths = []
			for _ in range(rng.weighted([0, 1, 2, 3], [1, 4, 3, 2])):
				kind = rng.choice(scenes.DEFECT_KINDS)
				truths.append({"label": kind, "box": scenes.add_defect(img, rng, kind)})
			draw.add_noise(img, rng, 4)
			iid = f"od-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": rng.choice(pool),
					"input": {"image": ctx.png(f"media/{iid}.png", img), "labels": list(scenes.DEFECT_KINDS)},
					"reference": {"objects": truths},
				}
			)
	return rows
