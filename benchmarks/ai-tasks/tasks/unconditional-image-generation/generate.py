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

"""Surface finish patches (brushed, bead-blasted, knurled, ground) as the reference set."""

from foames_ai_tasks import scenes
from foames_ai_tasks.synth import Rng


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	for s, n in (("dev", 32), ("test", 48)):
		for k in range(1, n + 1):
			kind = scenes.FINISHES[(k - 1) % len(scenes.FINISHES)]
			iid = f"uig-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": f"sample-{s}-{k:03d}",
					"input": {"sample_id": iid, "width": 32, "height": 32},
					"reference": {
						"image": ctx.png(f"reference-images/{iid}.png", scenes.finish(rng, kind)),
						"finish": kind,
					},
				}
			)
	return rows
