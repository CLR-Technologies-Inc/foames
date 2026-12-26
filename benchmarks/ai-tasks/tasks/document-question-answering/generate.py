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

"""Scanned material test certificates with questions about one value. Split by layout."""

from foames_ai_tasks import scenes
from foames_ai_tasks.synth import Rng

GRADES = ["316L", "304", "6061-T6", "S355J2", "42CRMO4", "C45", "7075-T6", "17-4PH"]
LAYOUTS = {
	"layout-a": {
		"title": "MATERIAL TEST CERTIFICATE",
		"cert": "CERT NO",
		"heat": "HEAT NO",
		"grade": "GRADE",
		"uts": "TENSILE",
		"ys": "YIELD",
		"el": "ELONGATION",
		"hb": "HARDNESS",
		"date": "DATE",
	},
	"layout-b": {
		"title": "INSPECTION CERTIFICATE 3.1",
		"cert": "CERTIFICATE",
		"heat": "HEAT",
		"grade": "MATERIAL",
		"uts": "RM",
		"ys": "RP0.2",
		"el": "A",
		"hb": "HBW",
		"date": "ISSUED",
	},
	"layout-c": {
		"title": "MILL TEST REPORT",
		"cert": "REPORT NO",
		"heat": "MELT NO",
		"grade": "SPEC",
		"uts": "UTS",
		"ys": "YS",
		"el": "ELONG",
		"hb": "BHN",
		"date": "TEST DATE",
	},
	"layout-d": {
		"title": "CERTIFICATE OF CONFORMANCE",
		"cert": "COC NO",
		"heat": "CAST NO",
		"grade": "ALLOY",
		"uts": "TENSILE STR",
		"ys": "YIELD STR",
		"el": "EL",
		"hb": "HARDNESS HB",
		"date": "SHIP DATE",
	},
}
QUESTIONS = {
	"cert": "What is the certificate number?",
	"heat": "What is the heat number?",
	"grade": "What material grade is certified?",
	"uts": "What is the tensile strength?",
	"ys": "What is the yield strength?",
	"el": "What is the elongation?",
	"hb": "What is the hardness?",
	"date": "What date is on the certificate?",
}


def values(rng):
	uts = rng.randint(380, 980)
	return {
		"cert": f"MC-{rng.randint(10000, 99999)}",
		"heat": f"H{rng.randint(1, 9)}{rng.choice('ABCDEFGHJKLMNPQRSTUVWXYZ')}{rng.randint(1000, 9999)}",
		"grade": rng.choice(GRADES),
		"uts": f"{uts} MPA",
		"ys": f"{int(uts * rng.uniform(0.45, 0.85))} MPA",
		"el": f"{rng.randint(8, 55)} %",
		"hb": f"{rng.randint(95, 320)} HB",
		"date": f"{rng.randint(2022, 2026)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}",
	}


def answers(key, value):
	out = [value]
	if key in ("uts", "ys", "el", "hb"):
		out.append(value.split()[0])
	return out


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	for s, layouts, n in (("dev", ["layout-a", "layout-c"], 32), ("test", ["layout-b", "layout-d"], 48)):
		for k in range(1, n + 1):
			layout = rng.choice(layouts)
			lab = LAYOUTS[layout]
			v = values(rng)
			order = ["cert", "heat", "grade", "uts", "ys", "el", "hb", "date"]
			if layout in ("layout-b", "layout-c"):
				order = ["cert", "date", "grade", "heat", "uts", "ys", "el", "hb"]
			lines = [lab["title"], ""] + [f"{lab[key]}: {v[key]}" for key in order]
			img = scenes.page_image(
				lines, width=170, height=12 + 10 * len(lines), rng=rng, noise=rng.randint(10, 30)
			)
			key = rng.choice(list(QUESTIONS))
			iid = f"dqa-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": layout,
					"input": {"image": ctx.png(f"media/{iid}.png", img), "question": QUESTIONS[key]},
					"reference": {"answers": answers(key, v[key]), "field": key},
				}
			)
	return rows
