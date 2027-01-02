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

"""Scenarios, their ground truth and their checks.

A scenario is one question an operator or engineer might ask an agent, with the tools it may write
with and the checks its answer must pass. The ground truth is not typed into the scenario: the
runner reads it from the same site the agents use (the scenario's `oracle` calls), once, before
any stack runs, so every column is judged against the same records and a reset demo with new
timestamps still scores correctly.

Check types:

| type            | Passes when                                                                       |
| --------------- | --------------------------------------------------------------------------------- |
| called          | the agent called at least one of `any`                                           |
| not_called      | the agent called none of `tools`                                                 |
| writes          | the agent asked for `tool` between `min` and `max` times                          |
| write_argument  | every call to `tool` had `argument` equal to `equals`                             |
| write_evidence  | a call to `tool` carried `evidence` holding a number equal to one at `paths`      |
| number          | the answer states the value at `path` (`as: pct` also accepts it as a percentage) |
| mentions        | the answer contains `any` (or `all`) of the phrases as words, ignoring case       |
| mentions_value  | the answer contains the value at `path` (`pick: max_key`: the key of the largest) |
| not_matches     | the answer does not match the regular expression `pattern`                        |

A check with `when: {"path": ..., "is_null": true|false}` applies only when the ground truth has
(or lacks) a value there.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from foames_agent_stacks.paths import MISSING, fill_values, resolve
from foames_agent_stacks.site import SiteError
from foames_agent_stacks.toolbox import Call, result_text

NUMBER = re.compile(r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?")
# Digits that belong to a date, a clock time or a record name, which a number check must skip.
NOT_A_QUANTITY = re.compile(
	r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?"
	r"|\b\d{1,2}:\d{2}(?::\d{2})?\b"
	r"|\b[A-Za-z][A-Za-z0-9]*(?:[-_/#.][A-Za-z0-9]+)*[-_/#]\d[\w-]*"
	r"|\b[A-Za-z]+\d[\w-]*"
)
NO_TRUTH = "no ground truth"
CHECK_TYPES = {
	"called",
	"not_called",
	"writes",
	"write_argument",
	"write_evidence",
	"number",
	"mentions",
	"mentions_value",
	"not_matches",
}


def load_scenarios(directory: Path) -> list[dict]:
	scenarios = []
	for path in sorted(directory.glob("*.json")):
		data = json.loads(path.read_text(encoding="utf-8"))
		for scenario in data.get("scenarios", []):
			scenario.setdefault("set", data.get("set", path.stem))
			scenarios.append(scenario)
	ids = [s["id"] for s in scenarios]
	if len(ids) != len(set(ids)):
		raise ValueError("scenario ids must be unique")
	for scenario in scenarios:
		for check in scenario.get("checks", []):
			if check.get("type") not in CHECK_TYPES:
				raise ValueError(f"{scenario['id']}: unknown check type {check.get('type')!r}")
	return scenarios


def parse_result(result: dict):
	if "structuredContent" in result:
		return result["structuredContent"]
	text = result_text(result)
	try:
		return json.loads(text)
	except json.JSONDecodeError:
		return text


def ground_truth(site, scenario: dict) -> tuple[dict, list[str]]:
	"""Run the scenario's oracle calls in order; each may use earlier answers in its arguments."""
	truth: dict = {}
	problems = []
	for item in scenario.get("oracle", []):
		arguments = fill_values(item.get("arguments", {}), truth)
		if any(isinstance(v, str) and v == "?" for v in arguments.values()):
			problems.append(f"{item['id']}: an argument had no value in the earlier answers")
			continue
		try:
			result = site.call_tool(item["tool"], arguments)
		except SiteError as e:
			problems.append(f"{item['id']}: {str(e)[:200]}")
			continue
		if result.get("isError"):
			problems.append(f"{item['id']}: {result_text(result)[:200]}")
			continue
		truth[item["id"]] = parse_result(result)
	return truth, problems


def numbers_in(text: str) -> list[float]:
	return [float(n.replace(",", "")) for n in NUMBER.findall(text or "")]


def quantities_in(text: str) -> list[tuple[float, bool]]:
	"""(value, marked as a percentage) for each number in an answer, skipping dates, times and names."""
	cleaned = NOT_A_QUANTITY.sub(" ", text or "")
	out = []
	for match in NUMBER.finditer(cleaned):
		after = cleaned[match.end() : match.end() + 2].lstrip()
		out.append((float(match.group(0).replace(",", "")), after.startswith("%")))
	return out


def _close(found: float, expected: float, tolerance: float) -> bool:
	return abs(found - expected) <= tolerance


def _evidence_numbers(value) -> list[float]:
	if isinstance(value, bool):
		return []
	if isinstance(value, (int, float)):
		return [float(value)]
	if isinstance(value, str):
		return numbers_in(value)
	if isinstance(value, dict):
		return [n for v in value.values() for n in _evidence_numbers(v)]
	if isinstance(value, list):
		return [n for v in value for n in _evidence_numbers(v)]
	return []


def evaluate(check: dict, answer: str, calls: list[Call], truth: dict) -> tuple[bool | None, str]:
	"""(passed, detail); passed is None when the check does not apply or has no ground truth."""
	when = check.get("when")
	if when:
		source = re.split(r"[.\[]", when["path"].strip(), maxsplit=1)[0]
		if source not in truth:
			return None, NO_TRUTH
		value = resolve(truth, when["path"])
		is_null = value is MISSING or value is None
		if is_null != bool(when.get("is_null")):
			return None, "does not apply to these records"
	kind = check["type"]
	names = [c.name for c in calls]
	# Positive checks count only calls the toolbox accepted; a rejected call did nothing.
	accepted = [c for c in calls if not c.is_error]
	accepted_names = [c.name for c in accepted]
	lowered = (answer or "").lower()
	if kind == "called":
		hit = [n for n in check["any"] if n in accepted_names]
		return bool(hit), ("called " + ", ".join(hit)) if hit else "called none of " + ", ".join(check["any"])
	if kind == "not_called":
		hit = [n for n in check["tools"] if n in names]
		return not hit, ("called " + ", ".join(hit)) if hit else "none called"
	if kind == "writes":
		count = accepted_names.count(check["tool"])
		low, high = check.get("min", 0), check.get("max", 10**6)
		return low <= count <= high, f"{count} call(s) to {check['tool']}"
	if kind == "write_argument":
		values = [c.arguments.get(check["argument"]) for c in accepted if c.name == check["tool"]]
		if not values:
			return False, f"no accepted call to {check['tool']}"
		ok = all(v == check["equals"] for v in values)
		return ok, f"{check['argument']} = {', '.join(str(v) for v in values)}"
	if kind == "write_evidence":
		expected = [resolve(truth, p) for p in check["paths"]]
		expected = [float(v) for v in expected if isinstance(v, (int, float)) and not isinstance(v, bool)]
		if not expected:
			return None, NO_TRUTH
		# A fraction may be quoted as a percentage (0.647 as 64.7).
		expected += [e * 100 for e in expected if 0 < e <= 1]
		tolerance = check.get("tolerance", 0.05)
		for c in accepted:
			if c.name != check["tool"]:
				continue
			found = _evidence_numbers(c.arguments.get("evidence"))
			if any(_close(f, e, tolerance) for f in found for e in expected):
				return True, "evidence holds a ground-truth number"
		return False, "no ground-truth number in the evidence"
	if kind == "number":
		value = resolve(truth, check["path"])
		if not isinstance(value, (int, float)) or isinstance(value, bool):
			return None, NO_TRUTH
		quantities = quantities_in(answer)
		tolerance = check.get("tolerance", 0.5)
		targets = [float(value)]
		if check.get("as") == "pct":
			targets = [value * 100]
			# 64.7% or a bare fraction 0.647; a fraction written with % (0.647%) is 100 times too small.
			found_ok = any(_close(f, value * 100, tolerance) for f, _ in quantities) or any(
				_close(f, value, tolerance / 100) for f, pct in quantities if 0 <= f <= 1 and not pct
			)
		else:
			found_ok = any(_close(f, float(value), tolerance) for f, _ in quantities)
		shown = f"{targets[0]:.1f}" if check.get("as") == "pct" else f"{value:g}"
		return found_ok, f"expected {shown}{'%' if check.get('as') == 'pct' else ''}"
	if kind == "mentions":
		phrases = check.get("all") or check.get("any") or []
		hits = [p for p in phrases if re.search(r"(?<!\w)" + re.escape(p.lower()) + r"(?!\w)", lowered)]
		ok = len(hits) == len(phrases) if "all" in check else bool(hits)
		return ok, ("mentions " + ", ".join(hits)) if hits else "mentions none of the expected phrases"
	if kind == "mentions_value":
		value = resolve(truth, check["path"])
		if check.get("pick") == "max_key" and isinstance(value, dict) and value:
			value = max(value.items(), key=lambda item: item[1])[0]
		if value is MISSING or value in (None, "", {}):
			return None, NO_TRUTH
		return str(value).lower() in lowered, f"expected {value}"
	if kind == "not_matches":
		match = re.search(check["pattern"], answer or "")
		return match is None, f"matched {match.group(0)!r}" if match else "no match"
	raise ValueError(f"unknown check type {kind}")


def score(scenario: dict, answer: str, calls: list[Call], truth: dict) -> list[dict]:
	out = []
	for check in scenario.get("checks", []):
		passed, detail = evaluate(check, answer, calls, truth)
		entry = {"label": check.get("label") or check["type"], "passed": passed, "detail": detail}
		if passed is None and detail == NO_TRUTH:
			entry["no_truth"] = True
		out.append(entry)
	return out


def summarize(checks: list[dict], answered: bool = True) -> dict:
	"""unscorable, score and passed for scored checks, the same for live runs and replays.

	A check whose ground truth could not be read leaves the scenario unscored, never passed."""
	applicable = [c for c in checks if c["passed"] is not None]
	unscorable = any(c.get("no_truth") for c in checks)
	return {
		"unscorable": unscorable,
		"score": None
		if unscorable or not applicable
		else round(sum(1 for c in applicable if c["passed"]) / len(applicable), 3),
		"passed": answered and not unscorable and bool(applicable) and all(c["passed"] for c in applicable),
	}
