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

"""Cloze sentences: (sentence with {} for the term, term). Processes are split by group."""

from foames_ai_tasks.synth import Rng

SENTENCES = {
	"molding": [
		("Raise the {} pressure if the parts show short shots.", "injection"),
		("Excess material at the parting line is called {}.", "flash"),
		("Dry the resin in the {} before loading the hopper.", "dryer"),
		("Sink marks often mean the {} time is too short.", "packing"),
		("The molten plastic enters the cavity through the {}.", "gate"),
		("Parts stick in the mold when the {} angle is too small.", "draft"),
	],
	"machining": [
		("Check the tool {} after every hundred parts.", "wear"),
		("Increase the spindle {} for a finer surface finish.", "speed"),
		("Flood the cut with {} to keep the insert cool.", "coolant"),
		("Remove the sharp edge with a {} tool.", "deburring"),
		("Zero the machine on the part with an edge {}.", "finder"),
		("A worn insert leaves a {} on the edge of the part.", "burr"),
	],
	"welding": [
		("Purge the joint with shielding {} before striking the arc.", "gas"),
		("Clean off the {} before the next pass.", "slag"),
		("Too much heat input can cause {} through the plate.", "burn"),
		("Grind the {} flush after the weld cools.", "bead"),
		("Check the wire {} speed before welding thin sheet.", "feed"),
		("Small balls of metal around the weld are called {}.", "spatter"),
	],
	"coating": [
		("Measure the dry film {} with a gauge.", "thickness"),
		("Degrease the part before applying the {}.", "primer"),
		("Runs and sags mean the coat is too {}.", "thick"),
		("Let the parts {} for ten minutes before the oven.", "flash"),
		("Cure the powder coat in the {} at the set temperature.", "oven"),
		("Poor adhesion is checked with a cross-hatch {} test.", "tape"),
	],
	"assembly": [
		("Tighten the bolts with a calibrated torque {}.", "wrench"),
		("Apply thread {} to the screws before fitting.", "locker"),
		("Press the {} into the housing until it seats.", "bearing"),
		("Fit a new {} ring on the shaft before closing.", "o"),
		("Scan the part {} before assembly starts.", "label"),
		("The station stops if the poka-yoke {} is not triggered.", "sensor"),
	],
}
PREFIX = ["", "Note: ", "Reminder: ", "Step 4. ", "Operator tip: "]


def generate(seed, ctx):
	rng = Rng(seed)
	procs = sorted(SENTENCES)
	order = rng.shuffle(list(procs))
	test_procs = set(order[:3])
	rows = []
	counts = {"dev": 0, "test": 0}
	for proc in procs:
		split = "test" if proc in test_procs else "dev"
		for sentence, term in SENTENCES[proc]:
			for p in rng.sample(PREFIX, 5):
				counts[split] += 1
				rows.append(
					{
						"id": f"fm-{split}-{counts[split]:03d}",
						"split": split,
						"group": proc,
						"input": {"text": p + sentence.format("[MASK]")},
						"reference": {"term": term},
					}
				)
	return rows
