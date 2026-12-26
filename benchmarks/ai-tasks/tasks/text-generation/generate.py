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

"""Shift records with open issues. Lines are split by group."""

from foames_ai_tasks import shiftlog as L
from foames_ai_tasks.synth import Rng

LINES = {
	"LINE-A": ["CNC-01", "CNC-02", "CNC-03", "PRESS-01"],
	"LINE-B": ["MOLD-04", "MOLD-05", "PACK-02"],
	"LINE-C": ["WELD-01", "WELD-02", "ROBOT-03", "PAINT-01"],
	"LINE-D": ["PRESS-07", "PRESS-08", "OVEN-02"],
	"LINE-E": ["LATHE-11", "LATHE-12", "MILL-05", "PACK-06"],
}
PLAN = {
	"LINE-A": ("dev", 10),
	"LINE-B": ("test", 10),
	"LINE-C": ("test", 10),
	"LINE-D": ("dev", 10),
	"LINE-E": ("test", 10),
}
DETAIL = {
	"machine down": [
		"spindle drive fault, waiting for the electrician",
		"hydraulic leak, machine locked out",
		"broken gripper finger, spare on order",
	],
	"quality hold": [
		"lot held for burrs on the bore",
		"first piece out of tolerance, QA to re-measure",
		"porosity found, 40 parts quarantined",
	],
	"andon call": [
		"material call open at the infeed",
		"maintenance call for a sticking clamp",
		"quality call for label print",
	],
	"maintenance overdue": [
		"weekly lube overdue by two days",
		"filter change past due",
		"light curtain test overdue",
	],
}


def reference_handover(shift, issues, facts):
	lines = [f"Handover {shift}."]
	for i in issues:
		lines.append(f"Open {i['kind']} {i['id']} on {i['machine']}: {i['detail']}.")
	lines.append(
		f"Downtime: {facts['total_minutes']} minutes over {facts['stops']} stops, mostly {facts['top_reason']}."
	)
	if issues:
		lines.append(f"First action: follow up {issues[0]['id']} on {issues[0]['machine']}.")
	return " ".join(lines)


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	counts = {"dev": 0, "test": 0}
	serial = 100
	for line in sorted(LINES):
		split, n = PLAN[line]
		machines = LINES[line]
		for _ in range(n):
			shift = f"{line} {rng.choice(['day', 'swing', 'night'])} shift"
			production = [
				{"machine": m, "good": rng.randint(300, 1500), "scrap": rng.randint(0, 40)} for m in machines
			]
			downtime = L.downtime_log(rng, rng.randint(4, 9), machines)
			issues = []
			for kind in rng.sample(list(DETAIL), rng.randint(1, 3)):
				serial += rng.randint(1, 9)
				prefix = {
					"machine down": "DT",
					"quality hold": "QH",
					"andon call": "AC",
					"maintenance overdue": "WO",
				}[kind]
				issues.append(
					{
						"kind": kind,
						"id": f"{prefix}-{serial}",
						"machine": rng.choice(machines),
						"detail": rng.choice(DETAIL[kind]),
					}
				)
			facts = L.downtime_facts(downtime)
			counts[split] += 1
			rows.append(
				{
					"id": f"tg-{split}-{counts[split]:03d}",
					"split": split,
					"group": line,
					"input": {
						"shift": shift,
						"production": production,
						"downtime": downtime,
						"open_issues": issues,
					},
					"reference": {
						"handover": reference_handover(shift, issues, facts),
						"facts": {k: v for k, v in facts.items() if not k.startswith("by_")},
						"by_machine": facts["by_machine"],
						"by_reason": facts["by_reason"],
					},
				}
			)
	return rows
