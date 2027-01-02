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

"""A small path language for reading values out of tool results, and `{...}` templates that use it.

`periods[shift=Coffee demo replay].oee` takes `periods`, the first list item whose `shift` is
"Coffee demo replay", then its `oee`. `[0]` takes an index. A template such as
`OEE {periods[0].oee|pct}%` fills each `{path|format}`; formats are `pct` (a fraction as a
percentage, one decimal), `int` and `round1`.
"""

from __future__ import annotations

import json
import re

SEGMENT = re.compile(r"([^.\[\]]+)?((?:\[[^\]]*\])*)")
SELECTOR = re.compile(r"\[([^\]]*)\]")
FIELD = re.compile(r"\{([^{}|]+)(?:\|(\w+))?\}")
MISSING = object()


def _split(path: str) -> list[str]:
	parts, depth, current = [], 0, ""
	for char in path:
		if char == "[":
			depth += 1
		elif char == "]":
			depth -= 1
		if char == "." and depth == 0:
			parts.append(current)
			current = ""
		else:
			current += char
	parts.append(current)
	return parts


def resolve(data, path: str):
	"""The value at `path`, or MISSING."""
	value = data
	for part in _split(path.strip()):
		match = SEGMENT.fullmatch(part)
		if not match:
			return MISSING
		key, selectors = match.group(1), match.group(2)
		if key is not None:
			if isinstance(value, str):
				try:
					value = json.loads(value)
				except json.JSONDecodeError:
					return MISSING
			if not isinstance(value, dict) or key not in value:
				return MISSING
			value = value[key]
		for selector in SELECTOR.findall(selectors or ""):
			value = _select(value, selector)
			if value is MISSING:
				return MISSING
	return value


def _select(value, selector: str):
	if not isinstance(value, list):
		return MISSING
	if re.fullmatch(r"-?\d+", selector):
		index = int(selector)
		return value[index] if -len(value) <= index < len(value) else MISSING
	key, _, wanted = selector.partition("=")
	for item in value:
		if isinstance(item, dict) and str(item.get(key.strip())) == wanted.strip():
			return item
	return MISSING


def format_value(value, fmt: str | None) -> str:
	if fmt == "pct" and isinstance(value, (int, float)):
		return f"{value * 100:.1f}"
	if fmt == "int" and isinstance(value, (int, float)):
		return str(round(value))
	if fmt == "round1" and isinstance(value, (int, float)):
		return f"{value:.1f}"
	return str(value)


def fill(template: str, data) -> str:
	"""`template` with every `{path|format}` replaced; a missing path becomes `?`."""

	def one(match):
		value = resolve(data, match.group(1))
		return "?" if value is MISSING else format_value(value, match.group(2))

	return FIELD.sub(one, template)


def fill_values(value, data):
	"""`value` (JSON-shaped) with `fill` applied to every string in it."""
	if isinstance(value, str):
		return fill(value, data)
	if isinstance(value, list):
		return [fill_values(v, data) for v in value]
	if isinstance(value, dict):
		return {k: fill_values(v, data) for k, v in value.items()}
	return value
