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

"""Lockout and restart procedure prompts (step subsets in a safe order, three machine colours)
with reference clips."""

from foames_ai_tasks import scenes
from foames_ai_tasks.synth import Rng

LOCKED_OUT = {"running": False, "isolator_on": False, "locked": True, "tagged": True, "door_open": True}
RUNNING = {"running": True, "isolator_on": True}


def clip(start, steps, colour):
	state = dict(start, colour=colour)
	frames = [scenes.panel(state)]
	for step in steps:
		state = scenes.apply_step(state, step)
		frames += [scenes.panel(state)] * 2
	return frames


# Steps every procedure keeps, so no prompt describes an unsafe sequence (for example starting
# the machine with the guard open, or opening the guard before isolating).
REQUIRED = {
	"lockout": {"stop the machine", "turn the isolator to OFF"},
	"restart": {"close the guard door", "remove the padlock", "turn the isolator to ON", "start the machine"},
}


def procedures():
	out = []
	for name, steps, start in (
		("lockout", scenes.PANEL_STEPS, RUNNING),
		("restart", scenes.RESTART_STEPS, LOCKED_OUT),
	):
		for mask in range(1, 32):
			chosen = [s for i, s in enumerate(steps) if mask >> i & 1]
			if len(chosen) >= 3 and REQUIRED[name] <= set(chosen):
				out.append((name, chosen, start))
	return out


def generate(seed, ctx):
	rng = Rng(seed)
	procs = rng.shuffle(procedures())  # 7 lockout + 2 restart procedures
	restart = [p for p in procs if p[0] == "restart"]
	lockout = [p for p in procs if p[0] == "lockout"]
	split_procs = {"dev": [restart[0], *lockout[:2]], "test": [restart[1], *lockout[2:]]}
	rows = []
	for s in ("dev", "test"):
		k = 0
		for g, (name, steps, start) in enumerate(split_procs[s], start=1):
			for colour in sorted(scenes.MACHINE_COLOURS):
				k += 1
				prompt = (
					f"Safety procedure clip, {name}, on a {colour} machine with a stack light, a rotary isolator and a guard door: "
					+ "; then ".join(steps)
					+ "."
				)
				iid = f"t2v-{s}-{k:03d}"
				rows.append(
					{
						"id": iid,
						"split": s,
						"group": f"procedure-{s}-{g}",
						"input": {"prompt": prompt},
						"reference": {
							"steps": steps,
							"example_clip": ctx.frames(
								f"reference-clips/{iid}", clip(start, steps, colour), 2.0
							),
						},
					}
				)
	return rows
