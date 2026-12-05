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

"""Performance monitoring periods: a planned window after qualification in which a stated number of
samples is taken and judged before the equipment or process is relied on in routine use. No Frappe
dependency.

The sample target comes from one of the published bases:

- **Fixed Count**: a number stated in the protocol.
- **ISO 2859-1**: the sample size for a lot size at an inspection level, from the standard's sample
  size code letters (general levels I, II, III and special levels S-1 to S-4), single sampling,
  normal inspection. The acceptance number for the chosen AQL is read from the standard's master
  table by the person who plans the period and entered with it.
- **Success Run**: the zero-failure sample size that demonstrates a reliability R with confidence C,
  n = ln(1 - C) / ln(R) (the success-run theorem used for design and process validation sampling).
- **Duration**: a time window only; the samples are whatever the window produced.

A period passes when the target is reached within the window, failures do not exceed the acceptance
number, and, when a capability minimum is set, the measurement's capability over the period reaches
it.
"""

from __future__ import annotations

import math
from datetime import date, datetime

from foames.foames_mes import spc

FIXED, ISO_2859, SUCCESS_RUN, DURATION = "Fixed Count", "ISO 2859-1", "Success Run", "Duration"
BASES = (FIXED, ISO_2859, SUCCESS_RUN, DURATION)

# ISO 2859-1 Table 1: lot size ranges (upper bounds) and code letters per inspection level
LOT_UPPER = (8, 15, 25, 50, 90, 150, 280, 500, 1200, 3200, 10000, 35000, 150000, 500000, None)
CODE_LETTERS = {
	"S-1": "AAAABBBBCCCCDDD",
	"S-2": "AAABBBCCCDDDEEE",
	"S-3": "AABBCCDDEEFFGGH",
	"S-4": "AABCCDEEFGGHJJK",
	"I": "AABCCDEFGHJKLMN",
	"II": "ABCDEFGHJKLMNPQ",
	"III": "BCDEFGHJKLMNPQR",
}
# ISO 2859-1 Table 2-A: sample size per code letter
SAMPLE_SIZE = {
	"A": 2,
	"B": 3,
	"C": 5,
	"D": 8,
	"E": 13,
	"F": 20,
	"G": 32,
	"H": 50,
	"J": 80,
	"K": 125,
	"L": 200,
	"M": 315,
	"N": 500,
	"P": 800,
	"Q": 1250,
	"R": 2000,
}

PLANNED, IN_PROGRESS, TARGET_MET, FAILED, ENDED_SHORT = (
	"Planned",
	"In Progress",
	"Target Met",
	"Failed",
	"Ended Short",
)


def _day(value) -> date | None:
	if value in (None, ""):
		return None
	if isinstance(value, datetime):
		return value.date()
	if isinstance(value, date):
		return value
	return date.fromisoformat(str(value)[:10])


def code_letter(lot_size: int, level: str = "II") -> str:
	"""The ISO 2859-1 sample size code letter for a lot size at an inspection level."""
	if level not in CODE_LETTERS:
		raise ValueError(f"unknown inspection level {level!r}; use one of {', '.join(CODE_LETTERS)}")
	lot = int(lot_size or 0)
	if lot < 2:
		raise ValueError("the lot size must be at least 2")
	for i, upper in enumerate(LOT_UPPER):
		if upper is None or lot <= upper:
			return CODE_LETTERS[level][i]
	raise AssertionError("unreachable")


def iso_2859_sample_size(lot_size: int, level: str = "II") -> int:
	"""The single-sampling, normal-inspection sample size for a lot size; never more than the lot (the
	standard says to inspect every item when the sample would be larger)."""
	return min(SAMPLE_SIZE[code_letter(lot_size, level)], int(lot_size))


def success_run_sample_size(reliability: float, confidence: float) -> int:
	"""Zero-failure sample size n with R^n <= 1 - C: n = ceil(ln(1 - C) / ln(R))."""
	r, c = float(reliability), float(confidence)
	if not 0 < r < 1 or not 0 < c < 1:
		raise ValueError("reliability and confidence must lie between 0 and 1 (exclusive)")
	return math.ceil(math.log(1 - c) / math.log(r) - 1e-9)


def sample_target(plan: dict) -> int | None:
	"""The number of samples a period's plan calls for, None for a Duration period.

	`plan`: basis, and fixed_count; lot_size and inspection_level; reliability and confidence."""
	basis = plan.get("basis")
	if basis == FIXED:
		n = int(plan.get("fixed_count") or 0)
		if n < 1:
			raise ValueError("a fixed count of at least 1 is needed")
		return n
	if basis == ISO_2859:
		return iso_2859_sample_size(int(plan.get("lot_size") or 0), plan.get("inspection_level") or "II")
	if basis == SUCCESS_RUN:
		return success_run_sample_size(plan.get("reliability"), plan.get("confidence"))  # skipcq: TYP-050
	if basis == DURATION:
		return None
	raise ValueError(f"unknown basis {basis!r}; use one of {', '.join(BASES)}")


def acceptance_number(plan: dict) -> int:
	"""Failures allowed: always 0 for a success run, else the plan's (default 0)."""
	if plan.get("basis") == SUCCESS_RUN:
		return 0
	return max(int(plan.get("acceptance_number") or 0), 0)


def evaluate(plan: dict, sampled: int, failures: int, today, values: list[float] | None = None) -> dict:
	"""Where a monitoring period stands.

	`plan`: the basis fields, start, end, and optionally lower_limit, upper_limit and min_ppk for a
	capability check on `values` (the measurement's readings in the window, in time order).
	Returns {"status", "target", "acceptance_number", "sampled", "failures", "progress",
	"capability", "problems"}."""
	today = _day(today)
	start, end = _day(plan.get("start")), _day(plan.get("end"))
	target = sample_target(plan)
	ac = acceptance_number(plan)
	sampled, failures = int(sampled or 0), int(failures or 0)
	out = {  # skipcq: TYP-068
		"target": target,
		"acceptance_number": ac,
		"sampled": sampled,
		"failures": failures,
		"progress": None if not target else min(sampled / target, 1.0),
		"capability": None,
		"problems": [],
	}
	if failures > sampled:
		out["problems"].append("More failures than samples")
	if failures > ac:
		out["status"] = FAILED  # skipcq: TYP-060
		out["problems"].append(f"{failures} failures exceed the acceptance number {ac}")
		return out
	minimum = plan.get("min_ppk")
	cap_ok = True
	if minimum not in (None, "", 0) and values is not None:
		cap = (
			spc.capability(values, lsl=plan.get("lower_limit"), usl=plan.get("upper_limit"))
			if len(values) >= 2
			else {}
		)
		out["capability"] = cap or None  # skipcq: TYP-060
		achieved = cap.get("ppk")
		if achieved is None or achieved < float(minimum) or cap.get("out_of_spec"):  # skipcq: TYP-050
			cap_ok = False
			out["problems"].append(
				f"Ppk {achieved if achieved is None else round(achieved, 3)} over {len(values)} readings does not reach {minimum}"
			)
	if start and today < start:
		out["status"] = PLANNED  # skipcq: TYP-060
		return out
	reached = target is None or sampled >= target
	over = end is not None and today > end
	if target is None:
		# a Duration period is judged when its window has ended
		if not over:
			out["status"] = IN_PROGRESS  # skipcq: TYP-060
		else:
			out["status"] = TARGET_MET if cap_ok else FAILED  # skipcq: TYP-060
		return out
	if reached:
		out["status"] = TARGET_MET if cap_ok else (FAILED if over else IN_PROGRESS)  # skipcq: TYP-060
		return out
	if over:
		out["status"] = ENDED_SHORT  # skipcq: TYP-060
		out["problems"].append(f"The window ended with {sampled} of {target} samples")
		return out
	out["status"] = IN_PROGRESS  # skipcq: TYP-060
	return out


def findings(periods: list[dict], today) -> list[dict]:
	"""Agent Suggestion dicts for open periods that failed, ended short of their target, or reached it
	and wait for review. Each period: name, title, status, target, sampled, failures, end."""
	out = []
	for p in periods:
		status = p.get("status")
		if status == FAILED:
			severity, title, text = (
				"Critical",
				f"Monitoring period {p['name']} failed",
				"Investigate the failures, raise a deviation, and decide whether qualification stands.",
			)
		elif status == ENDED_SHORT:
			severity, title, text = (
				"Warning",
				f"Monitoring period {p['name']} ended short of its sample target",
				f"It has {p.get('sampled')} of {p.get('target')} samples. Extend the window with a reason, "
				"or close it as not demonstrated.",
			)
		elif status == TARGET_MET:
			severity, title, text = (
				"Info",
				f"Monitoring period {p['name']} reached its target",
				"Review the samples and close the period.",
			)
		else:
			continue
		out.append(
			{
				"rule_key": f"monitoring:{status.lower().replace(' ', '-')}:{p['name']}",
				"category": "Quality",
				"severity": severity,
				"title": title,
				"suggestion": f"{p.get('title') or p['name']}: {text}",
				"reference_doctype": "Monitoring Period",
				"reference_name": p["name"],
				"evidence": {k: str(v) if isinstance(v, date) else v for k, v in p.items()},
			}
		)
	return out
