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

"""Workstation photos (tools on the bench, parts bins on the shelf) with questions."""

from foames_ai_tasks import draw, scenes
from foames_ai_tasks.synth import Rng

TOOLS = sorted(scenes.TOOL_SHAPES)


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	stations = [f"WS-{n:02d}" for n in range(1, 101)]
	for s, n in (("dev", 40), ("test", 60)):
		for k in range(1, n + 1):
			tools = rng.sample(TOOLS, rng.randint(1, 4))
			bins = [rng.choice(scenes.BIN_COLORS) for _ in range(rng.randint(1, 4))]
			img = scenes.workstation(rng, tools, bins)
			draw.add_noise(img, rng, 5)
			kind = rng.choice(["tool-count", "bin-colour", "tool-present", "bin-count"])
			if kind == "tool-count":
				q, a = "How many tools are on the bench?", str(len(tools))
			elif kind == "bin-colour":
				q, a = "What colour is the leftmost parts bin?", bins[0]
			elif kind == "tool-present":
				tool = rng.choice(TOOLS)
				q, a = f"Is there a {tool} on the bench?", "yes" if tool in tools else "no"
			else:
				q, a = "How many parts bins are on the shelf?", str(len(bins))
			iid = f"itt2-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": stations.pop(0),
					"input": {"image": ctx.png(f"media/{iid}.png", img), "question": q},
					"reference": {"answer": a, "kind": kind},
				}
			)
	return rows
