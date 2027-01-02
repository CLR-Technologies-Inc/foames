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

"""Recorded runs for Simulated mode.

A recorded run is one line of a results.jsonl from a live run of a vendor's own API against the
demo site (the `live` job of the agent-stacks workflow writes them; `recorded/` keeps the ones
published with the repository). Simulated mode shows the newest recording of a column's stacks for
the question, re-checked against the ground truth of the site the visitor is on, so the verdict
always matches today's data.
"""

from __future__ import annotations

import json
from pathlib import Path

from foames_agent_stacks.scenarios import score
from foames_agent_stacks.toolbox import Call


def load_recorded(*directories: Path) -> dict[tuple[str, str], dict]:
	"""(stack, scenario) -> the newest record that reached an answer, from every *.jsonl found."""
	best: dict[tuple[str, str], dict] = {}
	for directory in directories:
		if not directory or not Path(directory).is_dir():
			continue
		for path in sorted(Path(directory).glob("*.jsonl")):
			for line in path.read_text(encoding="utf-8").splitlines():
				try:
					record = json.loads(line)
				except json.JSONDecodeError:
					continue
				if not isinstance(record, dict) or record.get("stop") != "answer":
					continue
				if record.get("site") != "live" or str(record.get("api")) == "mock":
					continue
				key = (record.get("stack"), record.get("scenario"))
				if None in key:
					continue
				if key not in best or record.get("started_at", "") > best[key].get("started_at", ""):
					best[key] = record
	return best


def calls_of(record: dict) -> list[Call]:
	return [
		Call(
			c.get("name", ""),
			c.get("arguments") or {},
			c.get("result", ""),
			bool(c.get("is_error")),
			write=bool(c.get("write")),
			sent=bool(c.get("sent", True)),
		)
		for turn in record.get("turns") or []
		for c in turn.get("calls") or []
	]


def rescore(record: dict, scenario: dict, truth: dict) -> dict:
	"""The record with its checks run again against `truth`."""
	checks = score(scenario, record.get("answer", ""), calls_of(record), truth)
	applicable = [c for c in checks if c["passed"] is not None]
	return {
		**record,
		"checks": checks,
		"score": round(sum(1 for c in applicable if c["passed"]) / len(applicable), 3)
		if applicable
		else None,
		"passed": bool(applicable) and all(c["passed"] for c in applicable),
	}
