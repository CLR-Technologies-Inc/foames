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

"""Downtime logs with computed key facts. Lines are split by group."""

from foames_ai_tasks import shiftlog as L
from foames_ai_tasks.synth import Rng

LINES = {
	"LINE-A": ["CNC-01", "CNC-02", "CNC-03", "PRESS-01"],
	"LINE-B": ["MOLD-04", "MOLD-05", "PACK-02"],
	"LINE-C": ["WELD-01", "WELD-02", "ROBOT-03", "PAINT-01"],
	"LINE-D": ["PRESS-07", "PRESS-08", "OVEN-02"],
	"LINE-E": ["LATHE-11", "LATHE-12", "MILL-05", "PACK-06"],
}


def reference_summary(f):
	return (
		f"{f['stops']} stops cost {f['total_minutes']} minutes of downtime. "
		f"The main reason was {f['top_reason']} ({f['top_reason_minutes']} minutes). "
		f"{f['top_machine']} lost the most time ({f['top_machine_minutes']} minutes). "
		f"The longest stop was {f['longest_minutes']} minutes on {f['longest_machine']}."
	)


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	counts = {"dev": 0, "test": 0}
	plan = {
		"LINE-A": ("dev", 15),
		"LINE-B": ("test", 17),
		"LINE-C": ("test", 17),
		"LINE-D": ("dev", 15),
		"LINE-E": ("test", 16),
	}
	for line in sorted(LINES):
		split, n = plan[line]
		for _ in range(n):
			shift = rng.choice(["day", "swing", "night"])
			log = L.downtime_log(
				rng, rng.randint(6, 14), LINES[line], start_hour={"day": 6, "swing": 14, "night": 22}[shift]
			)
			facts = L.downtime_facts(log)
			counts[split] += 1
			rows.append(
				{
					"id": f"su-{split}-{counts[split]:03d}",
					"split": split,
					"group": line,
					"input": {"shift": f"{line} {shift} shift", "events": log},
					"reference": {
						"facts": {k: v for k, v in facts.items() if not k.startswith("by_")},
						"by_machine": facts["by_machine"],
						"by_reason": facts["by_reason"],
						"summary": reference_summary(facts),
					},
				}
			)
	return rows
