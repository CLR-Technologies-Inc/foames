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

"""A synthetic corpus of short maintenance and work-instruction passages, shared by the
retrieval, ranking and embedding tasks.

Queries are written with synonyms of the passage wording ("swap the drive belt" for "replace
the spindle belt"), so word overlap alone does not find the right passage.
"""

from __future__ import annotations

COMPONENTS = [
	("spindle belt", ["drive belt", "spindle drive belt"]),
	("hydraulic filter", ["oil filter", "hydraulic oil filter"]),
	("gripper fingers", ["gripper jaws", "gripper pads"]),
	("injection nozzle", ["nozzle tip", "barrel nozzle"]),
	("cutting insert", ["tool tip", "carbide insert"]),
	("conveyor belt", ["transport belt", "conveyor band"]),
	("vacuum cup", ["suction cup", "suction pad"]),
	("thermocouple", ["temperature sensor", "temperature probe"]),
	("seal jaw", ["sealing bar", "heat sealer jaw"]),
	("light curtain", ["safety curtain", "optical guard"]),
	("coolant pump", ["cutting fluid pump", "coolant feed pump"]),
	("air filter regulator", ["air prep unit", "pneumatic regulator"]),
]
ACTIONS = [
	("replace", ["change", "swap"]),
	("inspect", ["check", "examine"]),
	("clean", ["wipe down", "clear out"]),
	("calibrate", ["adjust", "zero"]),
	("lubricate", ["grease", "oil"]),
]
MACHINES = ["press", "lathe", "molding machine", "packaging line", "robot cell", "curing oven"]
STEPS = {
	"replace": "Lock out the {machine}, remove the worn {component}, fit the new one and record the change in the log",
	"inspect": "With the {machine} stopped, look for wear, cracks and loose fixings on the {component} and note the findings",
	"clean": "Isolate the {machine}, remove debris from the {component} with a lint-free cloth and approved cleaner",
	"calibrate": "Run the {machine} calibration routine for the {component} and compare the reading with the reference",
	"lubricate": "Apply the specified lubricant to the {component} of the {machine} and wipe off any excess",
}
INTERVAL = {
	"replace": "Do this when the wear indicator shows or at the planned interval.",
	"inspect": "Do this every shift.",
	"clean": "Do this daily or after a jam.",
	"calibrate": "Do this monthly and after any repair.",
	"lubricate": "Do this weekly.",
}


def passages() -> list[dict]:
	"""Every (action, component, machine) passage, with a stable id."""
	out = []
	for ci, (component, _) in enumerate(COMPONENTS):
		for ai, (action, _) in enumerate(ACTIONS):
			for mi, machine in enumerate(MACHINES):
				text = (
					f"{action.capitalize()} the {component} on the {machine}. "
					+ STEPS[action].format(machine=machine, component=component)
					+ ". "
					+ INTERVAL[action]
				)
				out.append(
					{"id": f"wi-{ci:02d}{ai}{mi}", "component": ci, "action": ai, "machine": mi, "text": text}
				)
	return out


def query(rng, ci: int, ai: int, mi: int) -> str:
	component = rng.choice(COMPONENTS[ci][1])
	action = rng.choice(ACTIONS[ai][1])
	machine = MACHINES[mi]
	forms = [
		f"How do I {action} the {component} on the {machine}?",
		f"{action} {component} {machine}",
		f"procedure to {action} the {component}, {machine}",
		f"what are the steps to {action} a {component} on a {machine}",
	]
	return rng.choice(forms)


def grade(p: dict, ci: int, ai: int, mi: int) -> int:
	"""3: same action, component and machine; 2: same action and component; 1: same component."""
	if p["component"] != ci:
		return 0
	if p["action"] != ai:
		return 1
	return 3 if p["machine"] == mi else 2
