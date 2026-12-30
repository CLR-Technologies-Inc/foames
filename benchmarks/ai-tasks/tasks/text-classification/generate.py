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

"""Synthetic downtime notes. Machines are split by group, so no machine is in both splits."""

from foames_ai_tasks.synth import Rng, split_by_group

LABELS = [
	"material shortage",
	"tool change",
	"jam",
	"electrical fault",
	"quality hold",
	"planned maintenance",
	"changeover",
	"waiting for operator",
]

PHRASES = {
	"material shortage": [
		"ran out of {mat}, waiting on the next delivery",
		"no {mat} at the line, kanban empty",
		"stopped, {mat} not staged",
		"starved: {mat} bin empty and nothing in the supermarket",
		"material handler late with {mat}",
	],
	"tool change": [
		"insert worn, swapped the {tool}",
		"changed {tool} after tool life counter hit limit",
		"broken {tool}, replaced and touched off",
		"dull {tool} giving bad finish, new one fitted",
		"tool wear alarm, {tool} replaced",
	],
	"jam": [
		"parts jammed in the {zone}",
		"{zone} blocked, cleared a stuck part",
		"misfeed at the {zone}, had to clear it by hand",
		"pile-up in the {zone} again",
		"part wedged sideways in the {zone}",
	],
	"electrical fault": [
		"drive fault on {axis}, reset the breaker",
		"lost power to the {zone} cabinet",
		"servo alarm {code} on {axis}",
		"tripped overload, electrician called",
		"e-stop circuit fault, would not reset",
	],
	"quality hold": [
		"first piece out of tolerance, holding for QA",
		"QA hold on lot, {defect} found",
		"parts quarantined, {defect} on the last batch",
		"waiting for inspection sign-off after {defect}",
		"stopped by quality: {defect} trend",
	],
	"planned maintenance": [
		"scheduled PM on the {zone}",
		"weekly lube and inspection",
		"preventive maintenance per plan, filters changed",
		"planned service window, belts checked",
		"PM work order: {zone} inspection",
	],
	"changeover": [
		"changeover to {part}",
		"setup for new job {part}",
		"die change for {part}",
		"switching fixtures for {part}",
		"product change, new program loaded for {part}",
	],
	"waiting for operator": [
		"no operator at station, on break coverage",
		"operator pulled to another line",
		"waiting for a qualified operator",
		"station unmanned during shift handover",
		"short staffed, machine idle",
	],
}
FILL = {
	"mat": ["resin", "coil stock", "fasteners", "bar stock", "labels", "cartons", "gaskets"],
	"tool": ["end mill", "drill", "insert", "tap", "punch", "reamer"],
	"zone": ["infeed", "outfeed chute", "transfer", "bowl feeder", "conveyor", "turntable"],
	"axis": ["X axis", "Y axis", "Z axis", "spindle", "indexer"],
	"code": ["A-417", "E-22", "SV-031", "F-90"],
	"defect": ["burrs", "porosity", "short shots", "scratches", "warp", "dents"],
	"part": ["PN-4471-B", "PN-2210-A", "PN-8805-C", "PN-1130-D", "PN-6620-E"],
}
PREFIX = ["", "", "", "down - ", "stop: ", "line stopped. ", "note: "]
SUFFIX = ["", "", "", " approx 20 min", " back up after 35 min", " restarted", " still down at end of shift"]
# Reasons are not equally common on a real floor; the weights make the majority baseline meaningful.
WEIGHTS = [5, 4, 4, 2, 2, 2, 3, 2]


def _fill(text, rng):
	for key, options in FILL.items():
		token = "{" + key + "}"
		while token in text:
			text = text.replace(token, rng.choice(options), 1)
	return text


def generate(seed, ctx):
	rng = Rng(seed)
	machines = [f"{kind}-{n:02d}" for kind in ("CNC", "PRESS", "MOLD", "PACK") for n in range(1, 9)]
	split = split_by_group(machines, rng, test_fraction=0.5)
	per_split = {"dev": 64, "test": 96}
	made = {"dev": 0, "test": 0}
	rows = []
	pool = {s: [m for m in machines if split[m] == s] for s in ("dev", "test")}
	for s in ("dev", "test"):
		while made[s] < per_split[s]:
			label = rng.weighted(LABELS, WEIGHTS)
			machine = rng.choice(pool[s])
			note = rng.choice(PREFIX) + _fill(rng.choice(PHRASES[label]), rng) + rng.choice(SUFFIX)
			if rng.random() < 0.3:
				note = note.lower()
			made[s] += 1
			rows.append(
				{
					"id": f"tc-{s}-{made[s]:03d}",
					"split": s,
					"group": machine,
					"input": {"note": note, "machine": machine, "labels": list(LABELS)},
					"reference": label,
				}
			)
	return rows
