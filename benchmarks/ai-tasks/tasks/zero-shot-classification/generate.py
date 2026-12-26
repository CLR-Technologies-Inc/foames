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

"""Symptom descriptions for 12 defect categories; dev sees 5, test 7 others (split by group)."""

from foames_ai_tasks.synth import Rng

CATEGORIES = {
	"scratch": (
		"A linear mark cut into the surface.",
		[
			"thin line scored into the face, can be felt with a fingernail",
			"long shallow groove across the coating",
			"fine lines in one direction on the polished face",
		],
	),
	"dent": (
		"A local depression from an impact.",
		[
			"shallow pushed-in area after the part was dropped",
			"round depression in the sheet, no crack",
			"surface caved in where the fixture clamp hit",
		],
	),
	"burr": (
		"Raised material left on an edge by machining.",
		[
			"sharp raised lip of metal on the drilled hole",
			"edge catches a glove after the cut",
			"thin rolled-over metal on the slot edge",
		],
	),
	"porosity": (
		"Small gas voids in a casting or weld.",
		[
			"tiny holes visible after machining the cast face",
			"pin-sized cavities in the weld bead",
			"spongy-looking area on the cut surface of the casting",
		],
	),
	"crack": (
		"A fracture in the material.",
		[
			"fine line that opens up under dye penetrant",
			"split running from the corner of the bend",
			"fracture line near the weld toe",
		],
	),
	"delamination": (
		"Layers of a laminate or coating separating.",
		[
			"the layers of the composite panel have come apart at the edge",
			"coating lifts off in sheets when tape is pulled",
			"bubble between the plies of the board",
		],
	),
	"flash": (
		"Thin excess material at a parting line.",
		[
			"thin fin of plastic along the seam where the mold halves meet",
			"extra material squeezed out at the joint line of the casting",
			"papery edge of rubber around the molded seal",
		],
	),
	"sink mark": (
		"A local depression over a thick section of a molding.",
		[
			"shallow dip on the face opposite the rib",
			"surface pulled in over the boss",
			"dimple over the thick wall section of the molded cover",
		],
	),
	"weld spatter": (
		"Droplets of metal fused next to a weld.",
		[
			"small balls of metal stuck around the seam",
			"beads of metal sprayed onto the panel near the joint",
			"rough dots of fused wire next to the fillet",
		],
	),
	"corrosion": (
		"Chemical attack of the surface, such as rust.",
		[
			"orange-brown powder on the steel after storage",
			"white crusty deposit on the aluminum fitting",
			"pitted surface with reddish staining",
		],
	),
	"misalignment": (
		"Parts or features not in their intended position relative to each other.",
		[
			"the two halves do not line up, step at the joint",
			"holes are offset so the bolt will not go through",
			"label applied crooked and shifted to one side",
		],
	),
	"contamination": (
		"Foreign material on or in the part.",
		[
			"dark specks embedded in the clear plastic",
			"oily film on the surface before painting",
			"hair-like fibers trapped under the coating",
		],
	),
}
DEV = ["scratch", "dent", "burr", "porosity", "crack"]
LEAD = ["", "Customer reports: ", "Inspector note - ", "Line QC: ", "Found at final inspection: "]
TAIL = [
	"",
	" on two parts of the lot",
	" near the mounting face",
	", seen under the bench light",
	", lot on hold",
]


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	counts = {"dev": 0, "test": 0}
	for split, cats in (("dev", DEV), ("test", [c for c in CATEGORIES if c not in DEV])):
		options = [{"name": c, "definition": CATEGORIES[c][0]} for c in cats]
		for cat in cats:
			for _ in range(12 if split == "dev" else 15):
				text = rng.choice(LEAD) + rng.choice(CATEGORIES[cat][1]) + rng.choice(TAIL)
				shown = rng.shuffle(list(options))
				counts[split] += 1
				rows.append(
					{
						"id": f"zs-{split}-{counts[split]:03d}",
						"split": split,
						"group": f"{split}-categories",
						"input": {"description": text[0].upper() + text[1:], "categories": shown},
						"reference": cat,
					}
				)
	return rows
