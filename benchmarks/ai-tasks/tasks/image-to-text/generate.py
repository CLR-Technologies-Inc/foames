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

"""Part labels and motor nameplates rendered as images. Split by label layout."""

from foames_ai_tasks import scenes
from foames_ai_tasks.synth import Rng, part_number


def _lines(rng, layout):
	pn = part_number(rng)
	sn = f"SN {rng.randint(1000, 9999)}-{rng.randint(1, 9999):04d}"
	lot = f"LOT {rng.randint(10, 99)}{rng.choice('ABCDEFGHJK')}{rng.randint(100, 999)}"
	volts = rng.choice(["24V DC", "230V AC", "400V AC", "48V DC", "120V AC"])
	amps = f"{rng.randint(1, 30)}.{rng.randint(0, 9)}A"
	kw = f"{rng.randint(1, 15)}.{rng.randint(0, 9)} KW"
	rpm = f"{rng.choice([1450, 1475, 2900, 960, 1720])} RPM"
	date = f"{rng.randint(2019, 2026)}-{rng.randint(1, 12):02d}"
	return {
		"part-label": [pn, sn, f"QTY {rng.randint(1, 500)}"],
		"lot-label": [lot, pn, f"EXP {date}"],
		"motor-plate": [f"{volts} {amps}", f"{kw} {rpm}", sn],
		"drive-plate": [f"IN {volts}", f"OUT {amps}", f"MFD {date}"],
		"tool-tag": [
			f"T{rng.randint(1, 60):02d} D{rng.randint(2, 32)}.{rng.randint(0, 9)}",
			f"L {rng.randint(40, 180)}.{rng.randint(0, 9)}",
			sn,
		],
		"valve-tag": [
			f"PV-{rng.randint(100, 999)}",
			f"{rng.randint(2, 40)} BAR MAX",
			f"DN{rng.choice([15, 25, 40, 50, 80])}",
		],
	}[layout]


LAYOUTS = ["part-label", "lot-label", "motor-plate", "drive-plate", "tool-tag", "valve-tag"]


def generate(seed, ctx):
	rng = Rng(seed)
	dev_layouts, test_layouts = (
		["part-label", "motor-plate", "tool-tag"],
		["lot-label", "drive-plate", "valve-tag"],
	)
	rows = []
	for s, layouts, n in (("dev", dev_layouts, 30), ("test", test_layouts, 45)):
		for k in range(1, n + 1):
			layout = rng.choice(layouts)
			lines = _lines(rng, layout)
			img = scenes.label_image(lines, width=110, height=34, rng=rng, noise=rng.randint(10, 40))
			iid = f"itt-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": layout,
					"input": {"image": ctx.png(f"media/{iid}.png", img)},
					"reference": "\n".join(lines),
				}
			)
	return rows
