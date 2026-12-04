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

"""Helpers shared by the manufacturing-data track (mfgdata) and the machining study (machining).

They live here so that neither module imports the other: mfgdata imports machining to run its
stages, and machining needs only these. Standard library only.
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from .paths import repo_root

D2_N2 = 2 / math.sqrt(math.pi)  # d2 for moving ranges of two, written out rather than taken from FoaMES
TOL = 1e-9


def _foames(*names):
	"""FoaMES's pure modules, by name, from the checkout under test."""
	root = repo_root()
	if str(root) not in sys.path:
		sys.path.insert(0, str(root))
	from foames.foames_mes import counters, ecl, kpi, oee, spc
	from foames.foames_process_mining import discovery, eventlog

	mods = {
		"counters": counters,
		"ecl": ecl,
		"kpi": kpi,
		"oee": oee,
		"spc": spc,
		"discovery": discovery,
		"eventlog": eventlog,
	}
	return tuple(mods[n] for n in names) if len(names) != 1 else mods[names[0]]


def _published_paths(folder: Path, pattern: str):
	"""Ignore internal staging directories left behind by an interrupted fetch or extraction.

	Inspect relative directory components so the staging root itself remains publishable, and an
	ordinary file whose name starts with ``.fetch-`` remains usable.
	"""
	for path in folder.rglob(pattern):
		relative = path.relative_to(folder)
		directories = relative.parts if path.is_dir() else relative.parent.parts
		if not any(part.startswith(".fetch-") for part in directories):
			yield path


@dataclass
class Check:
	id: str
	passed: bool
	expected: object = None
	observed: object = None
	detail: str = ""

	def as_dict(self):
		return {
			"id": self.id,
			"passed": self.passed,
			"expected": self.expected,
			"observed": self.observed,
			"detail": self.detail,
		}


def _close(a, b, tol=TOL) -> bool:
	return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(a)), abs(float(b)))


def independent_imr(values, baseline):
	base = values[:baseline]
	mr = [abs(b - a) for a, b in pairwise(base)]
	cl = sum(base) / len(base)
	sigma = (sum(mr) / len(mr)) / D2_N2
	return cl, cl + 3 * sigma, cl - 3 * sigma, sigma
