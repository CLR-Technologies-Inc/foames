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

"""Defect report pairs. Grade 5: same defect, location and part; 4: same, other wording and
order; 3: same defect and part, other location; 2: same defect, other part; 1: related defect;
0: unrelated. Part families are split by group."""

from foames_ai_tasks.synth import Rng

DEFECTS = {
	"scratch": ["scratch", "surface scratch", "scored line", "scuff mark"],
	"dent": ["dent", "dented area", "impact mark", "depression"],
	"crack": ["crack", "hairline crack", "fracture line", "split"],
	"porosity": ["porosity", "pinholes", "gas pores", "voids in the surface"],
	"burr": ["burr", "sharp edge left from machining", "raised edge", "unremoved burr"],
	"discoloration": ["discoloration", "dark staining", "heat tint", "color change"],
	"warp": ["warp", "warped flange", "bowing", "flatness out of spec"],
	"flash": ["flash", "excess material at the parting line", "thin fin of plastic", "overflow at the seam"],
}
RELATED = {
	"scratch": "dent",
	"dent": "scratch",
	"crack": "porosity",
	"porosity": "crack",
	"burr": "flash",
	"flash": "burr",
	"discoloration": "warp",
	"warp": "discoloration",
}
LOCATIONS = [
	"on the top face",
	"near the mounting hole",
	"along the left edge",
	"on the inner bore",
	"at the corner radius",
	"under the label area",
]
FAMILIES = {
	"housings": ["front housing", "rear housing", "battery cover"],
	"brackets": ["mounting bracket", "support arm", "hinge plate"],
	"shafts": ["drive shaft", "output shaft", "idler pin"],
	"panels": ["side panel", "door skin", "access panel"],
	"fittings": ["elbow fitting", "tee connector", "valve body"],
}
FORMS = [
	"{defect} {location} of the {part}",
	"{part}: {defect} {location}",
	"found {defect} {location}, {part}",
	"{part} rejected for {defect} {location}",
]


def _report(rng, defect, location, part):
	text = rng.choice(FORMS).format(defect=rng.choice(DEFECTS[defect]), location=location, part=part)
	return text[0].upper() + text[1:]


def generate(seed, ctx):
	rng = Rng(seed)
	fams = sorted(FAMILIES)
	rng.shuffle(fams)
	test_fams = set(fams[:3])
	rows = []
	counts = {"dev": 0, "test": 0}
	for fam in sorted(FAMILIES):
		split = "test" if fam in test_fams else "dev"
		parts = FAMILIES[fam]
		for _ in range(40):
			grade = rng.choice([0, 1, 2, 3, 4, 5])
			d = rng.choice(sorted(DEFECTS))
			loc = rng.choice(LOCATIONS)
			part = rng.choice(parts)
			a = _report(rng, d, loc, part)
			if grade == 5:
				b = _report_same_wording(a, rng, d, loc, part)
			elif grade == 4:
				b = _report(rng, d, loc, part)
			elif grade == 3:
				b = _report(rng, d, rng.choice([x for x in LOCATIONS if x != loc]), part)
			elif grade == 2:
				b = _report(rng, d, rng.choice(LOCATIONS), rng.choice([p for p in parts if p != part]))
			elif grade == 1:
				b = _report(rng, RELATED[d], loc, part)
			else:
				other = rng.choice([x for x in DEFECTS if x not in (d, RELATED[d])])
				b = _report(rng, other, rng.choice(LOCATIONS), rng.choice(parts))
			counts[split] += 1
			rows.append(
				{
					"id": f"ss-{split}-{counts[split]:03d}",
					"split": split,
					"group": fam,
					"input": {"text_a": a, "text_b": b},
					"reference": {"grade": grade},
				}
			)
	return rows


def _report_same_wording(a, rng, d, loc, part):
	"""The same report in another sentence form, keeping the defect wording of ``a``."""
	for word in DEFECTS[d]:
		if word in a.lower():
			forms = [f.format(defect=word, location=loc, part=part) for f in FORMS]
			forms = [f[0].upper() + f[1:] for f in forms if f[0].upper() + f[1:] != a]
			return rng.choice(forms)
	return a
