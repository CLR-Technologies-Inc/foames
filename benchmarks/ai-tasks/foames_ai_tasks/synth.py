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

"""Shared helpers for the synthetic dataset generators.

``Rng`` draws everything from ``random.Random.random()`` alone, whose Mersenne Twister output
is fixed for a seed on every Python version and platform, so a generator writes the same bytes
everywhere and the dataset hash in its manifest holds. The vocabulary is invented for the suite:
machine and part identifiers follow a made-up pattern, operators are numbered roles, and no
company, product, person or place is named.
"""

from __future__ import annotations

import math
import random

MACHINE_TYPES = ["CNC", "PRESS", "LATHE", "MOLD", "WELD", "PAINT", "PACK", "OVEN", "MILL", "ROBOT"]
LINES = ["LINE-A", "LINE-B", "LINE-C", "LINE-D"]
SHIFTS = ["day", "swing", "night"]
DEFECTS = ["scratch", "dent", "porosity", "burr", "crack", "discoloration", "short shot", "warp"]
TOOLS = ["torque wrench", "caliper", "hex key", "scanner", "gauge block", "deburring tool"]


class Rng:
	"""A seeded random source built only on ``random()``."""

	def __init__(self, seed: int):
		self._r = random.Random(seed)

	def random(self) -> float:
		return self._r.random()

	def uniform(self, a: float, b: float) -> float:
		return a + (b - a) * self._r.random()

	def randint(self, a: int, b: int) -> int:
		"""Integer in [a, b], both ends included."""
		return a + min(b - a, int(self._r.random() * (b - a + 1)))

	def choice(self, seq):
		return seq[min(len(seq) - 1, int(self._r.random() * len(seq)))]

	def shuffle(self, seq: list) -> list:
		for i in range(len(seq) - 1, 0, -1):
			j = min(i, int(self._r.random() * (i + 1)))
			seq[i], seq[j] = seq[j], seq[i]
		return seq

	def sample(self, seq, k: int) -> list:
		pool = list(seq)
		self.shuffle(pool)
		return pool[:k]

	def gauss(self, mu: float = 0.0, sigma: float = 1.0) -> float:
		u1 = max(self._r.random(), 1e-12)
		u2 = self._r.random()
		return mu + sigma * math.sqrt(-2.0 * math.log(u1)) * math.cos(2 * math.pi * u2)

	def weighted(self, options: list, weights: list[float]):
		total = sum(weights)
		x = self._r.random() * total
		acc = 0.0
		for opt, w in zip(options, weights, strict=False):
			acc += w
			if x < acc:
				return opt
		return options[-1]


def machine_id(rng: Rng, kind: str | None = None) -> str:
	kind = kind or rng.choice(MACHINE_TYPES)
	return f"{kind}-{rng.randint(1, 24):02d}"


def part_number(rng: Rng) -> str:
	return f"PN-{rng.randint(1000, 9899)}-{rng.choice('ABCDEFGH')}"


def operator_role(rng: Rng) -> str:
	return f"operator {rng.randint(1, 40)}"


def split_by_group(groups: list[str], rng: Rng, test_fraction: float = 0.5) -> dict[str, str]:
	"""Assign whole groups to dev or test, so no group appears in both."""
	uniq = sorted(set(groups))
	rng.shuffle(uniq)
	n_test = max(1, round(len(uniq) * test_fraction))
	test = set(uniq[:n_test])
	return {g: ("test" if g in test else "dev") for g in uniq}


def r4(x: float) -> float:
	"""Round for storage so files are short and stable."""
	return float(f"{x:.4f}")
