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

"""WER of the speech recognition judge's transcript of the audio against the sentence (a
model-judge score); CER as secondary."""

from foames_ai_tasks import media, voice
from foames_ai_tasks import metrics as M
from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item

METRICS = {
	"wer": {
		"higher_is_better": False,
		"description": "Word error rate of the ASR judge's transcript against the sentence.",
	},
	"cer": {
		"higher_is_better": False,
		"description": "Character error rate of the ASR judge's transcript against the sentence.",
	},
}
JUDGED_METRICS = ("wer", "cer")
ORACLE = {"max": 0.0}


def check(pred, item, ctx):
	try:
		samples, rate = media.read_wav(ctx.resolve(pred["audio"]))
	except (media.MediaError, OSError, ValueError) as exc:
		raise Malformed(f"not a readable WAV: {exc}") from None
	if not 0.2 <= len(samples) / rate <= 30:
		raise Malformed(f"audio is {len(samples) / rate:.2f} s; it must be 0.2 to 30 s")
	return pred


def _chars(text):
	return list(" ".join(M.wer_tokens(text)))


def item_stats(pred, item, ctx):
	judged = (ctx.judges.get(item.id) or {}).get("asr") or {}
	text = (
		judged.get("text") if pred is not None and isinstance(judged.get("text"), str) else None
	)  # no transcript: empty
	ref = item.reference["text"]
	return {
		"w_err": M.edit_distance(M.wer_tokens(text), M.wer_tokens(ref)),
		"w_len": len(M.wer_tokens(ref)),
		"c_err": M.edit_distance(_chars(text), _chars(ref)),
		"c_len": len(_chars(ref)),
	}


def aggregate(stats, items, ctx):
	wl = sum(s["w_len"] for s in stats)
	cl = sum(s["c_len"] for s in stats)
	return {
		"wer": sum(s["w_err"] for s in stats) / wl if wl else 0.0,
		"cer": sum(s["c_err"] for s in stats) / cl if cl else 0.0,
	}


def oracle(item, out_dir, ctx):
	"""The surrogate voice reading the sentence: exact for the default surrogate-asr judge."""
	dest = out_dir / "speech.wav"
	media.write_wav(dest, [0.0] * 800 + voice.render_surrogate(item.input["text"], 8000) + [0.0] * 800, 8000)
	return {"audio": str(dest)}


def examples(ctx):
	d = ctx.run_dir / "examples" / "text-to-speech"
	d.mkdir(parents=True, exist_ok=True)
	media.write_wav(d / "ok.wav", [0.0] * 4000, 8000)
	media.write_wav(d / "short.wav", [0.0] * 100, 8000)
	it = item(
		"x1", {"text": "Lock out the press."}, {"text": "Lock out the press."}
	)  # 4 words, 18 characters
	ctx.judges["x1"] = {"asr": {"text": "lock out the press"}}
	ctx.judges["x2"] = {"asr": {"text": "lock up the press"}}
	it2 = item("x2", {"text": "Lock out the press."}, {"text": "Lock out the press."})
	return [
		example(
			"judge hears the sentence",
			"correct",
			[it],
			[{"audio": "examples/text-to-speech/ok.wav"}],
			{"wer": 0.0, "cer": 0.0},
		),
		# "up" for "out": one word in four; the character edits are counted by edit_distance.
		example(
			"judge hears one word wrong",
			"incorrect",
			[it2],
			[{"audio": "examples/text-to-speech/ok.wav"}],
			{"wer": 0.25, "cer": M.edit_distance(list("lock up the press"), list("lock out the press")) / 18},
		),
		example(
			"audio too short",
			"malformed",
			[it],
			[{"audio": "examples/text-to-speech/short.wav"}],
			{"wer": 1.0, "cer": 1.0},
		),
	]
