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

"""Shift handover packs: a typed downtime log, a defect photo and a spoken operator note in;
a written report and a marked-up photo out. Split by the machine named in the spoken note."""

from foames_ai_tasks import audio as A
from foames_ai_tasks import draw, scenes
from foames_ai_tasks.media import Image
from foames_ai_tasks.synth import Rng, split_by_group

REQUEST = (
	"Write a short shift handover report that covers every downtime event in the log and the "
	"operator's spoken note, and return a copy of the photo with the defect marked by a red box."
)


def log_events(rng, k):
	events, used = [], set()
	while len(events) < k:
		machine, n = rng.choice(A.MACHINES), str(rng.randint(1, 12))
		if (machine, n) in used:
			continue
		used.add((machine, n))
		events.append(
			{
				"time": f"{rng.randint(6, 21):02d}:{rng.choice([0, 15, 30, 45]):02d}",
				"machine": machine,
				"n": n,
				"minutes": str(rng.choice([5, 10, 15, 20, 30, 45, 60])),
				"reason": rng.choice(A.REASONS),
			}
		)
	return sorted(events, key=lambda e: e["time"])


def marked(photo, box):
	out = photo.rgb()
	x, y, w, h = (int(v) for v in box)
	draw.rect_outline(out, x - 3, y - 3, w + 6, h + 6, (220, 30, 30))
	draw.rect_outline(out, x - 2, y - 2, w + 4, h + 4, (220, 30, 30))
	return out


def report(events, note_text, defect_kind):
	lines = ["Shift handover report", "", "Downtime:"]
	for e in events:
		lines.append(f"- {e['time']} {e['machine']} {e['n']}: down {e['minutes']} minutes, {e['reason']}.")
	lines += [
		"",
		f"Operator note: {note_text}.",
		"",
		f"Quality: the photo shows a {defect_kind}; it is marked in red.",
	]
	return "\n".join(lines)


def generate(seed, ctx):
	rng = Rng(seed)
	split = split_by_group(list(A.MACHINES), rng, test_fraction=0.5)
	counts = {"dev": 0, "test": 0}
	want = {"dev": 6, "test": 18}
	rows = []
	while counts["dev"] < want["dev"] or counts["test"] < want["test"]:
		note_text, note = A.operator_note(rng)
		s = split[note["machine"]]
		if counts[s] >= want[s]:
			continue
		counts[s] += 1
		iid = f"a2a-{s}-{counts[s]:03d}"
		events = log_events(rng, rng.randint(2, 4))
		log = "\n".join(
			f"{e['time']}  {e['machine']} {e['n']}  down {e['minutes']} min  {e['reason']}" for e in events
		)
		photo = scenes.surface(rng)
		kind = rng.choice(scenes.DEFECT_KINDS)
		box = scenes.add_defect(photo, rng, kind)
		speech = [0.0] * int(0.2 * A.RATE) + ctx.speak(note_text, A.RATE) + [0.0] * int(0.2 * A.RATE)
		mixed = A.mix_at_snr(speech, A.shop_noise(rng, len(speech)), rng.uniform(12, 20))
		rows.append(
			{
				"id": iid,
				"split": s,
				"group": note["machine"],
				"input": {
					"request": REQUEST,
					"downtime_log": log,
					"photo": ctx.png(f"media/{iid}-photo.png", photo),
					"voice_note": ctx.wav(f"media/{iid}-note.wav", mixed, A.RATE),
				},
				"reference": {
					"events": events,
					"note": note,
					"defect_kind": kind,
					"defect_box": box,
					"example_report": report(events, note_text, kind),
					"example_image": ctx.png(f"reference-images/{iid}.png", marked(photo, box)),
				},
			}
		)
	return rows
