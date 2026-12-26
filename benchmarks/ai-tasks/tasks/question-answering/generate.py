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

"""Procedures with several numeric settings; one question per item. Split by procedure."""

from foames_ai_tasks.synth import Rng

# (step template, question template, value generator)
STEPS = {
	"molding": [
		(
			"Set the barrel temperature to {v} C.",
			"What barrel temperature does the procedure set?",
			lambda r: r.randint(190, 260),
		),
		(
			"Set the mold temperature to {v} C.",
			"What mold temperature is required?",
			lambda r: r.randint(40, 90),
		),
		(
			"Set the injection pressure to {v} bar.",
			"What injection pressure should be used?",
			lambda r: r.randint(600, 1400),
		),
		(
			"Hold for {v} s before ejecting.",
			"How long is the hold before ejection?",
			lambda r: r.randint(4, 20),
		),
		("Set the screw speed to {v} rpm.", "What screw speed is specified?", lambda r: r.randint(60, 180)),
	],
	"assembly": [
		(
			"Torque the clamp bolts to {v} Nm.",
			"What torque is specified for the clamp bolts?",
			lambda r: r.randint(10, 80),
		),
		(
			"Torque the cover screws to {v} Nm.",
			"What torque do the cover screws get?",
			lambda r: r.randint(2, 9),
		),
		(
			"Apply {v} g of grease to the bearing seat.",
			"How much grease goes on the bearing seat?",
			lambda r: r.randint(2, 15),
		),
		(
			"Press the bushing in with {v} kN.",
			"What press force is used for the bushing?",
			lambda r: r.randint(5, 40),
		),
	],
	"machining": [
		(
			"Set the spindle speed to {v} rpm.",
			"What spindle speed does the procedure call for?",
			lambda r: r.randint(800, 6000),
		),
		("Set the feed rate to {v} mm/min.", "What feed rate is set?", lambda r: r.randint(100, 900)),
		("Use a depth of cut of {v} mm.", "What depth of cut should be used?", lambda r: r.randint(1, 6)),
		(
			"Set the coolant concentration to {v} %.",
			"What coolant concentration is required?",
			lambda r: r.randint(4, 10),
		),
	],
	"curing": [
		(
			"Preheat the oven to {v} C.",
			"To what temperature is the oven preheated?",
			lambda r: r.randint(80, 180),
		),
		("Cure for {v} min.", "How long is the cure?", lambda r: r.randint(20, 120)),
		(
			"Cool to below {v} C before handling.",
			"Below what temperature may parts be handled?",
			lambda r: r.randint(30, 60),
		),
		("Set the ramp rate to {v} C/min.", "What ramp rate is used?", lambda r: r.randint(2, 10)),
	],
	"welding": [
		("Set the welding current to {v} A.", "What welding current is set?", lambda r: r.randint(90, 260)),
		(
			"Set the wire feed speed to {v} m/min.",
			"What wire feed speed is specified?",
			lambda r: r.randint(3, 14),
		),
		(
			"Set the shielding gas flow to {v} l/min.",
			"What shielding gas flow does the procedure give?",
			lambda r: r.randint(10, 25),
		),
		(
			"Preheat the joint to {v} C.",
			"To what temperature is the joint preheated?",
			lambda r: r.randint(50, 200),
		),
	],
	"packaging": [
		(
			"Set the seal jaw temperature to {v} C.",
			"What seal jaw temperature is required?",
			lambda r: r.randint(120, 200),
		),
		("Set the seal dwell time to {v} ms.", "What seal dwell time is set?", lambda r: r.randint(150, 900)),
		("Set the film tension to {v} N.", "What film tension is specified?", lambda r: r.randint(20, 90)),
		("Set the line speed to {v} packs/min.", "What line speed is used?", lambda r: r.randint(30, 120)),
	],
}
FILLER = [
	"Check that the guards are closed.",
	"Confirm the work order number on the traveler.",
	"Wipe the fixture with a lint-free cloth.",
	"Record the start time in the log.",
	"Verify the previous lot was cleared from the station.",
	"Inspect the first part against the drawing.",
]


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	procedures = []
	for kind in STEPS:
		for n in range(1, 6):
			procedures.append((kind, f"{kind}-proc-{n}"))
	rng.shuffle(procedures)
	test_ids = {p for _, p in procedures[:18]}
	counter = {"dev": 0, "test": 0}
	for kind, pid in procedures:
		split = "test" if pid in test_ids else "dev"
		templates = rng.sample(STEPS[kind], len(STEPS[kind]))
		values = [(t, q, f(rng)) for t, q, f in templates]
		lines = []
		for t, _, v in values:
			if rng.random() < 0.5:
				lines.append(rng.choice(FILLER))
			lines.append(t.replace("{v}", str(v)))
		procedure = "\n".join(f"{i}. {text}" for i, text in enumerate(lines, start=1))
		for t, q, v in rng.sample(values, 3 if split == "dev" else 5):
			answer = t.split("{v}")[1].strip().rstrip(".")
			unit = answer.split(" ")[0] if answer else ""
			text = f"{v} {unit}".strip()
			counter[split] += 1
			rows.append(
				{
					"id": f"qa-{split}-{counter[split]:03d}",
					"split": split,
					"group": pid,
					"input": {"procedure": procedure, "question": q},
					"reference": {"answers": [text, str(v)]},
				}
			)
	return rows
