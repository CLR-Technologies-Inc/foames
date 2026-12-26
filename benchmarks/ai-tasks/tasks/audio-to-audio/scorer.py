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

"""SI-SDR improvement over the noisy input, in dB; the output's SI-SDR as secondary."""

import shutil

from foames_ai_tasks import media
from foames_ai_tasks import metrics as M
from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"si_sdr_improvement": {
		"higher_is_better": True,
		"description": "Mean of SI-SDR(output) - SI-SDR(input) against the clean speech, dB.",
	},
	"si_sdr": {
		"higher_is_better": True,
		"description": "Mean SI-SDR of the output against the clean speech, dB.",
	},
}
ORACLE = {"min": 20.0}
FLOOR, CEIL = -30.0, 50.0  # per-item SI-SDR is clipped so one silent or exact output cannot dominate


def _clip(v):
	return max(FLOOR, min(CEIL, v))


def _wav(path):
	try:
		return media.read_wav(path)
	except (media.MediaError, OSError, ValueError) as exc:
		raise Malformed(f"not a readable WAV: {exc}") from None


def check(pred, item, ctx):
	samples, rate = _wav(ctx.resolve(pred["audio"]))
	ref, ref_rate = _wav(ctx.media(item.reference["audio"]))
	if rate != ref_rate or abs(len(samples) - len(ref)) > rate // 100:
		raise Malformed(f"output must be {ref_rate} Hz and {len(ref)} samples long")
	pred = dict(pred)
	pred["_samples"] = samples
	return pred


def item_stats(pred, item, ctx):
	clean, _ = _wav(ctx.media(item.reference["audio"]))
	noisy, _ = _wav(ctx.media(item.input["audio"]))
	base = _clip(M.si_sdr(noisy, clean))
	out = FLOOR if pred is None else _clip(M.si_sdr(pred["_samples"], clean))  # failed: silence
	return {"sdr": out, "gain": out - base}


def aggregate(stats, items, ctx):
	return {"si_sdr_improvement": mean([s["gain"] for s in stats]), "si_sdr": mean([s["sdr"] for s in stats])}


def oracle(item, out_dir, ctx):
	dest = out_dir / "clean.wav"
	shutil.copyfile(ctx.media(item.reference["audio"]), dest)
	return {"audio": str(dest)}


def examples(ctx):
	import math

	d = ctx.run_dir / "examples" / "audio-to-audio"
	d.mkdir(parents=True, exist_ok=True)
	rate = 8000
	clean = [0.3 * math.sin(2 * math.pi * 500 * i / rate) for i in range(800)]
	hum = [0.3 * math.sin(2 * math.pi * 60 * i / rate) for i in range(800)]
	noisy = [c + h for c, h in zip(clean, hum, strict=False)]
	half = [c + 0.5 * h for c, h in zip(clean, hum, strict=False)]
	for name, sig in (("clean", clean), ("noisy", noisy), ("half", half)):
		media.write_wav(d / f"{name}.wav", sig, rate)
	media.write_wav(d / "short.wav", clean[:100], rate)
	it = item("x1", {"audio": str(d / "noisy.wav")}, {"audio": str(d / "clean.wav")})

	def sdr(name):
		return _clip(M.si_sdr(media.read_wav(d / f"{name}.wav")[0], clean))

	base = sdr("noisy")
	return [
		example(
			"clean speech returned",
			"correct",
			[it],
			[{"audio": "examples/audio-to-audio/clean.wav"}],
			{"si_sdr_improvement": sdr("clean") - base, "si_sdr": sdr("clean")},
		),
		example(
			"hum halved",
			"incorrect",
			[it],
			[{"audio": "examples/audio-to-audio/half.wav"}],
			{"si_sdr_improvement": sdr("half") - base, "si_sdr": sdr("half")},
		),
		example(
			"output too short",
			"malformed",
			[it],
			[{"audio": "examples/audio-to-audio/short.wav"}],
			{"si_sdr_improvement": FLOOR - base, "si_sdr": FLOOR},
		),
	]
