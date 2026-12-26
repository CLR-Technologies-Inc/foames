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

"""Machined surfaces with one or two defects and a pixel mask of the defect area. Split by lot."""

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.media import Image
from foames_ai_tasks.synth import Rng, split_by_group

SIZE = 48


def generate(seed, ctx):
	rng = Rng(seed)
	lots = [f"LOT-{n:03d}" for n in range(1, 21)]
	split = split_by_group(lots, rng, test_fraction=0.6)
	rows = []
	for s, n in (("dev", 30), ("test", 45)):
		pool = [lot for lot in lots if split[lot] == s]
		for k in range(1, n + 1):
			img = scenes.surface(rng, SIZE, base=rng.randint(130, 175))
			mask = [0] * (SIZE * SIZE)
			for _ in range(rng.randint(1, 2)):
				scenes.add_defect(img, rng, rng.choice(scenes.DEFECT_KINDS), mask)
			draw.add_noise(img, rng, 4)
			iid = f"seg-{s}-{k:03d}"
			ref = Image(SIZE, SIZE, 1, bytearray(255 if b else 0 for b in mask))
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": rng.choice(pool),
					"input": {"image": ctx.png(f"media/{iid}.png", img)},
					"reference": {
						"mask": ctx.png(f"reference-masks/{iid}.png", ref),
						"width": SIZE,
						"height": SIZE,
					},
				}
			)
	return rows
