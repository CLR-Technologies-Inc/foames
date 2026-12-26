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

"""Alert-sound briefs (event, pattern, pitch and length) with a reference sound for each."""

from foames_ai_tasks import genkit
from foames_ai_tasks.synth import Rng

RATE = 16000
EVENTS = [
	"a conveyor is about to start",
	"a robot cell door is open",
	"a hopper is nearly empty",
	"a batch has finished",
	"a press needs a die change",
	"a coolant level is low",
	"a pallet is ready for pickup",
	"a quality hold was placed on a lot",
]
PITCH = {"low": 440.0, "medium": 880.0, "high": 1760.0}


def render(pattern, beeps, pitch, total_s):
	hz = PITCH[pitch]
	n_total = int(total_s * RATE)
	out = [0.0] * n_total
	if pattern == "beeps":
		slot = n_total // beeps
		on = int(slot * 0.5)
		for b in range(beeps):
			for i, v in enumerate(genkit.tone(on, RATE, hz)):
				out[b * slot + i] = v
	elif pattern == "rising":
		out = genkit.tone(n_total, RATE, hz / 2, end_hz=hz, fade=0.05)
	else:  # two-tone: each repeat is two notes back to back, then a pause
		slot = n_total // beeps
		note = int(slot * 0.35)
		for b in range(beeps):
			pos = b * slot
			for f in (hz, hz * 0.75):
				for i, v in enumerate(genkit.tone(note, RATE, f)):
					out[pos + i] = v
				pos += note
	return out


def generate(seed, ctx):
	rng = Rng(seed)
	combos = []
	for event in EVENTS:
		for pattern in ("beeps", "rising", "two-tone"):
			combos.append((event, pattern))
	combos = rng.shuffle(combos)  # 24 combinations, each used once
	rows = []
	for s, picks in (("dev", combos[:8]), ("test", combos[8:])):
		for k, (event, pattern) in enumerate(picks, start=1):
			pitch = rng.choice(sorted(PITCH))
			total = rng.choice([1.0, 1.5, 2.0, 2.5])
			beeps = rng.randint(2, 4) if pattern != "rising" else 1
			if pattern == "beeps":
				brief = f"Alert sound for when {event}: {beeps} short {pitch}-pitched beeps, about {total} s in total."
			elif pattern == "rising":
				brief = f"Alert sound for when {event}: one smooth tone rising to a {pitch} pitch, about {total} s long."
			else:
				brief = f"Alert sound for when {event}: a two-tone {pitch}-pitched chime repeated {beeps} times, about {total} s in total."
			iid = f"t2a-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": f"alert-{s}-{k:03d}",
					"input": {"brief": brief},
					"reference": {
						"event": event,
						"pattern": pattern,
						"pitch": pitch,
						"duration_s": total,
						"bursts": beeps,  # beeps, chime repeats, or 1 for a rising tone
						"example_audio": ctx.wav(
							f"reference-audio/{iid}.wav", render(pattern, beeps, pitch, total), RATE
						),
					},
				}
			)
	return rows
