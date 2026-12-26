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

"""Synthetic shop-floor sound for the audio tasks: motor hum, machine faults and mixing."""

from __future__ import annotations

import math

RATE = 8000


def hum(rng, n: int, rate: int = RATE, base_hz: float | None = None, level: float = 0.1) -> list[float]:
	"""Motor hum: a fundamental with harmonics, slow wobble and a little broadband noise."""
	f0 = base_hz or rng.uniform(45, 120)
	phases = [rng.uniform(0, 2 * math.pi) for _ in range(4)]
	amps = [1.0, 0.5, 0.3, 0.15]
	wob = rng.uniform(0.2, 0.8)
	out = []
	for i in range(n):
		t = i / rate
		v = sum(
			a * math.sin(2 * math.pi * f0 * (k + 1) * t + p)
			for k, (a, p) in enumerate(zip(amps, phases, strict=False))
		)
		v *= 1 + 0.05 * math.sin(2 * math.pi * wob * t)
		out.append(level * (v / 2 + rng.gauss(0, 0.15)))
	return out


def impulses(rng, n: int, rate: int, period_s: float, level: float, ring_hz: float = 2500.0) -> list[float]:
	"""Periodic decaying rings, as from a damaged bearing race."""
	out = [0.0] * n
	step = max(1, int(period_s * rate))
	decay = int(0.004 * rate)
	start = rng.randint(0, step - 1)
	for s in range(start, n, step):
		a = level * rng.uniform(0.7, 1.3)
		for i in range(min(decay * 3, n - s)):
			out[s + i] += a * math.exp(-i / decay) * math.sin(2 * math.pi * ring_hz * i / rate)
	return out


def bursts(rng, n: int, rate: int, per_s: float, level: float) -> list[float]:
	"""Random short broadband bursts, as from cavitation or loose parts rattling."""
	out = [0.0] * n
	count = max(1, int(per_s * n / rate))
	for _ in range(count):
		s = rng.randint(0, max(0, n - 1))
		length = int(rng.uniform(0.005, 0.02) * rate)
		for i in range(min(length, n - s)):
			out[s + i] += level * rng.gauss(0, 1)
	return out


def modulate(samples: list[float], rate: int, hz: float, depth: float) -> list[float]:
	return [v * (1 + depth * math.sin(2 * math.pi * hz * i / rate)) for i, v in enumerate(samples)]


def add(*tracks: list[float]) -> list[float]:
	n = max(len(t) for t in tracks)
	out = [0.0] * n
	for t in tracks:
		for i, v in enumerate(t):
			out[i] += v
	return out


def power(samples: list[float]) -> float:
	return sum(v * v for v in samples) / len(samples) if samples else 0.0


def mix_at_snr(signal: list[float], noise: list[float], snr_db: float) -> list[float]:
	"""signal + noise scaled so the signal-to-noise ratio is ``snr_db`` (signal power over its
	active length versus noise power)."""
	ps = power([v for v in signal if abs(v) > 0]) or 1e-9  # active (non-silent) samples only
	pn = power(noise) or 1e-9
	g = math.sqrt(ps / (pn * 10 ** (snr_db / 10)))
	n = max(len(signal), len(noise))
	sig = signal + [0.0] * (n - len(signal))
	noi = noise + [0.0] * (n - len(noise))
	return clip([s + g * v for s, v in zip(sig, noi, strict=False)])


def clip(samples: list[float], limit: float = 0.99) -> list[float]:
	return [max(-limit, min(limit, v)) for v in samples]


MACHINES = ["press", "lathe", "mold", "pack line", "robot cell", "oven"]
REASONS = ["jam", "tool change", "material shortage", "quality hold", "drive fault", "changeover"]
NOTE_FORMS = [
	"{machine} {n} stopped at {hh} {mm} for a {reason}",
	"{machine} {n} down {minutes} minutes {reason}",
	"{reason} on {machine} {n} back up after {minutes} minutes",
	"{machine} {n} {reason} part {part} on hold",
	"start {machine} {n} after {reason} check {part}",
]


def operator_note(rng) -> tuple[str, dict]:
	"""A short spoken operator note and the facts in it (all lower case, digits as numerals)."""
	facts = {
		"machine": rng.choice(MACHINES),
		"n": str(rng.randint(1, 12)),
		"reason": rng.choice(REASONS),
		"minutes": str(rng.choice([5, 10, 15, 20, 25, 30, 40, 45, 60, 90])),
		"hh": str(rng.randint(6, 22)),
		"mm": f"{rng.choice([0, 15, 30, 45]):02d}",
		"part": f"{rng.randint(1000, 9899)}",
	}
	form = rng.choice(NOTE_FORMS)
	text = form.format(**facts)
	used = {k: v for k, v in facts.items() if "{" + k + "}" in form}
	return text, used


def shop_noise(rng, n: int, rate: int = RATE) -> list[float]:
	"""Background for speech: motor hum plus occasional rattles."""
	return add(hum(rng, n, rate, level=0.2), bursts(rng, n, rate, per_s=rng.uniform(0.5, 3), level=0.15))
