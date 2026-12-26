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

"""Rated primary (rubric_score, from blinded raters); automatic length error and burst count."""

import shutil

from foames_ai_tasks import genkit
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"rubric_score": {
		"higher_is_better": True,
		"description": "Mean rubric score (1-5) from at least two blinded raters.",
	},
	"duration_error_s": {
		"higher_is_better": False,
		"description": "Mean absolute difference between the sound's length and the length in the brief, in seconds.",
	},
	"beep_count_accuracy": {
		"higher_is_better": True,
		"description": "Share of sounds with the brief's number of separate loud segments (beeps, chime repeats, or one rising tone).",
	},
}


def check(pred, item, ctx):
	pred = dict(pred)
	samples, rate = genkit.read_sound(ctx.resolve(pred["audio"]))
	pred["_len"] = len(samples) / rate
	pred["_bursts"] = genkit.count_bursts(samples, rate)
	return pred


def item_stats(pred, item, ctx):
	ref = item.reference
	if pred is None:  # a failed item is scored as silence of zero length
		return {"err": ref["duration_s"], "count": 0.0}
	return {
		"err": abs(pred["_len"] - ref["duration_s"]),
		"count": 1.0 if pred["_bursts"] == ref["bursts"] else 0.0,
	}


def aggregate(stats, items, ctx):
	return {
		"duration_error_s": mean([s["err"] for s in stats]),
		"beep_count_accuracy": mean([s["count"] for s in stats]),
	}


def oracle(item, out_dir, ctx):
	dest = out_dir / "alert.wav"
	shutil.copyfile(ctx.media(item.reference["example_audio"]), dest)
	return {"audio": str(dest)}


def examples(ctx):
	from foames_ai_tasks import media

	d = ctx.run_dir / "examples" / "text-to-audio"
	d.mkdir(parents=True, exist_ok=True)
	rate = 8000
	beep = genkit.tone(rate // 4, rate, 880)
	gap = [0.0] * (rate // 4)
	media.write_wav(d / "three.wav", beep + gap + beep + gap + beep + gap, rate)  # 1.5 s, three beeps
	media.write_wav(d / "one.wav", beep + [0.0] * (rate // 4), rate)  # 0.5 s, one beep
	media.write_wav(d / "blip.wav", beep[:400], rate)  # 0.05 s: too short
	it = item("x1", {"brief": "3 short beeps, about 1.5 s"}, {"duration_s": 1.5, "bursts": 3})
	return [
		example(
			"three beeps in 1.5 s",
			"correct",
			[it],
			[{"audio": "examples/text-to-audio/three.wav"}],
			{"duration_error_s": 0.0, "beep_count_accuracy": 1.0},
		),
		example(
			"one beep in 0.5 s",
			"incorrect",
			[it],
			[{"audio": "examples/text-to-audio/one.wav"}],
			{"duration_error_s": 1.0, "beep_count_accuracy": 0.0},
		),
		example(
			"sound shorter than 0.2 s",
			"malformed",
			[it],
			[{"audio": "examples/text-to-audio/blip.wav"}],
			{"duration_error_s": 1.5, "beep_count_accuracy": 0.0},
		),
	]
