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

"""Synthetic shift records shared by the summarization, handover and report tasks, and the
claim checks their scorers use.

A claim check reads the numbers and machine identifiers in a generated text and calls one
unsupported when it is neither in the records nor one of the values derived from them (totals,
counts, maxima). It counts invented specifics; it cannot judge wording, so the rated tasks
leave that to raters.
"""

from __future__ import annotations

import re

REASONS = ["jam", "tool change", "material shortage", "electrical fault", "quality hold", "changeover"]
MACHINE_RE = re.compile(r"\b([A-Z]{2,6})[- ](\d{1,2})\b")
NUMBER_RE = re.compile(r"(?<![\w.-])(\d+(?:\.\d+)?)(?![\w])")
_WORDS = {
	w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())
}


def downtime_log(rng, n_events: int, machines: list[str], start_hour: int = 6) -> list[dict]:
	t = start_hour * 60 + rng.randint(0, 20)
	out = []
	for _ in range(n_events):
		t += rng.randint(10, 50)
		minutes = rng.randint(3, 55)
		out.append(
			{
				"start": f"{(t // 60) % 24:02d}:{t % 60:02d}",
				"machine": rng.choice(machines),
				"reason": rng.weighted(REASONS, [5, 3, 3, 1, 2, 2]),
				"minutes": minutes,
			}
		)
		t += minutes
	return out


def downtime_facts(log: list[dict]) -> dict:
	by_machine: dict[str, int] = {}
	by_reason: dict[str, int] = {}
	for e in log:
		by_machine[e["machine"]] = by_machine.get(e["machine"], 0) + e["minutes"]
		by_reason[e["reason"]] = by_reason.get(e["reason"], 0) + e["minutes"]
	longest = max(log, key=lambda e: (e["minutes"], e["start"]))
	top_machine = max(sorted(by_machine), key=lambda m: by_machine[m])
	top_reason = max(sorted(by_reason), key=lambda r: by_reason[r])
	return {
		"total_minutes": sum(e["minutes"] for e in log),
		"stops": len(log),
		"top_reason": top_reason,
		"top_reason_minutes": by_reason[top_reason],
		"top_machine": top_machine,
		"top_machine_minutes": by_machine[top_machine],
		"longest_minutes": longest["minutes"],
		"longest_machine": longest["machine"],
		"by_machine": by_machine,
		"by_reason": by_reason,
	}


def norm_machine(text: str) -> str:
	m = MACHINE_RE.fullmatch(text.strip())
	return f"{m.group(1).upper()}-{int(m.group(2)):02d}" if m else text.strip().upper()


def machines_in(text: str) -> set[str]:
	return {f"{m.group(1).upper()}-{int(m.group(2)):02d}" for m in MACHINE_RE.finditer(text)}


def numbers_in(text: str) -> list[float]:
	"""Numbers in a text, leaving out the digits of machine identifiers and of hh:mm times."""
	stripped = MACHINE_RE.sub(" ", text)
	times = re.findall(r"\b(\d{1,2}):(\d{2})\b", stripped)
	stripped = re.sub(r"\b\d{1,2}:\d{2}\b", " ", stripped)
	out = [float(n) for n in NUMBER_RE.findall(stripped)]
	return out + [float(h) for h, _ in times] + [float(m) for _, m in times]


def mentions_number(text: str, value: float) -> bool:
	if any(abs(n - value) < 1e-9 for n in numbers_in(text)):
		return True
	words = re.findall(r"[a-z]+", text.lower())
	return any(_WORDS.get(w) == value for w in words)


def mentions_machine(text: str, machine: str) -> bool:
	return norm_machine(machine) in machines_in(text)


def mentions_phrase(text: str, phrase: str) -> bool:
	return phrase.lower() in text.lower()


def unsupported_claims(text: str, allowed_numbers: set[float], allowed_machines: set[str]) -> int:
	allowed_m = {norm_machine(m) for m in allowed_machines}
	bad = sum(1 for m in machines_in(text) if m not in allowed_m)
	bad += sum(1 for n in numbers_in(text) if not any(abs(n - a) < 1e-9 for a in allowed_numbers))
	return bad
