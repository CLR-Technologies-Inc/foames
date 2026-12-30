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

"""Speech for the audio tasks: a surrogate signal for pipeline checks, or a TTS command.

The speech tasks need spoken operator notes. The suite records no person's voice, so speech
comes from a synthetic voice chosen when the dataset is generated:

- ``surrogate`` (the default): each character of the text becomes a short tone, one frequency
  per character. It is fully deterministic and lets the suite, its mock adapter and its tests
  exercise every speech task end to end, but it is not speech. Results on the surrogate voice
  are marked unpublishable.
- ``cmd:<command line>``: any text-to-speech program that writes a WAV file. ``{text}`` is
  replaced by a file holding the text and ``{wav}`` by the output path, for example
  ``cmd:espeak-ng -v en-us -w {wav} -f {text}``. The program's output is resampled to the
  task's rate. Record the program and its version with published results; the dataset hash in
  the result identifies the exact audio.
"""

from __future__ import annotations

import math
import subprocess
import tempfile
from pathlib import Path

from foames_ai_tasks import media
from foames_ai_tasks.adapters import split_command

SURROGATE_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789.-"
_BASE_HZ = 400.0
_STEP_HZ = 60.0
_TONE_S = 0.03
_GAP_S = 0.01
_SPACE_S = 0.05
_AMP = 0.3


def surrogate_text(text: str) -> str:
	"""The text as the surrogate voice can say it: lower case, known characters, single spaces."""
	keep = "".join(c if c in SURROGATE_ALPHABET else " " for c in text.lower())
	return " ".join(keep.split())


def render_surrogate(text: str, rate: int) -> list[float]:
	out: list[float] = []
	tone_n = int(_TONE_S * rate)
	gap = [0.0] * int(_GAP_S * rate)
	fade = max(1, int(0.005 * rate))
	for ch in surrogate_text(text):
		if ch == " ":
			out += [0.0] * int(_SPACE_S * rate)
			continue
		freq = _BASE_HZ + _STEP_HZ * SURROGATE_ALPHABET.index(ch)
		for i in range(tone_n):
			env = min(1.0, i / fade, (tone_n - 1 - i) / fade)
			out.append(_AMP * env * math.sin(2 * math.pi * freq * i / rate))
		out += gap
	return out


def _goertzel(frame: list[float], freq: float, rate: int) -> float:
	w = 2 * math.pi * freq / rate
	coeff = 2 * math.cos(w)
	s1 = s2 = 0.0
	for x in frame:
		s0 = x + coeff * s1 - s2
		s2, s1 = s1, s0
	return s1 * s1 + s2 * s2 - coeff * s1 * s2


def decode_surrogate(samples: list[float], rate: int) -> str:
	"""Read surrogate speech back to text. Used by the mock adapter, never for scoring models."""
	hop = max(1, int(0.005 * rate))
	energies = []
	for i in range(0, len(samples) - hop + 1, hop):
		seg = samples[i : i + hop]
		energies.append(sum(v * v for v in seg) / hop)
	if not energies:
		return ""
	floor = sorted(energies)[len(energies) // 5]
	thr = max(floor * 6, 0.25 * (_AMP**2) / 2 * 0.2, 1e-6)
	active = [e > thr for e in energies]
	segments = []
	i = 0
	while i < len(active):
		if active[i]:
			j = i
			while j < len(active) and active[j]:
				j += 1
			segments.append((i, j))
			i = j
		else:
			i += 1
	text = []
	prev_end = None
	min_frames = max(1, int(0.012 * rate / hop))
	for start, end in segments:
		if end - start < min_frames:
			continue
		if prev_end is not None and (start - prev_end) * hop / rate > (_SPACE_S + _GAP_S) * 0.7:
			text.append(" ")
		frame = samples[start * hop : end * hop]
		mid = frame[len(frame) // 6 : len(frame) - len(frame) // 6] or frame
		best = max(
			range(len(SURROGATE_ALPHABET)),
			key=lambda k: _goertzel(mid, _BASE_HZ + _STEP_HZ * k, rate),
		)
		n_chars = max(1, round((end - start) * hop / rate / (_TONE_S + _GAP_S)))
		text.append(SURROGATE_ALPHABET[best] * min(n_chars, 1))
		prev_end = end
	return "".join(text).strip()


def render(voice: str, text: str, rate: int) -> list[float]:
	if voice == "surrogate":
		return render_surrogate(text, rate)
	if voice.startswith("cmd:"):
		return _render_command(voice[4:], text, rate)
	raise ValueError(f"unknown voice {voice!r}: use 'surrogate' or 'cmd:<tts command>'")


def _render_command(command: str, text: str, rate: int) -> list[float]:
	with tempfile.TemporaryDirectory(prefix="fat-voice-") as tmp:
		txt = Path(tmp) / "text.txt"
		wav = Path(tmp) / "out.wav"
		txt.write_text(text, encoding="utf-8")
		argv = [a.replace("{text}", str(txt)).replace("{wav}", str(wav)) for a in split_command(command)]
		subprocess.run(argv, check=True, capture_output=True, timeout=120)
		samples, src_rate = media.read_wav(wav)
	return media.resample(samples, src_rate, rate)


def is_publishable(voice: str | None) -> bool:
	return voice is not None and voice != "surrogate"
