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

"""Build tests/fixtures/coffee-synthetic.json: a recording in the runner's format whose tool list
is the real FoaMES MCP catalogue and whose answers are shaped like the site's, with values from the
coffee example's replay (examples/coffee). It lets the scripted agents and the unit tests run with
no site. It is synthetic: live runs record their own answers from a real site.

    python benchmarks/agent-stacks/tests/make_fixture.py
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE.parent))

from foames_agent_stacks.site import RECORDING_FORMAT, canonical

from foames.foames_mcp.protocol import format_result
from foames.foames_mcp.tools import INSTRUCTIONS, TOOLS

END = datetime(2027, 1, 1, 12, 0, 0)
PACKAGING = "DEMO-ASSET-PACKAGING"


def coffee():
	sys.path.insert(0, str(REPO / "examples" / "coffee"))
	spec = importlib.util.spec_from_file_location(
		"foames_coffee_build", REPO / "examples" / "coffee" / "build.py"
	)
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module.build_data()


def fmt(value) -> str:
	return value.strftime("%Y-%m-%d %H:%M:%S")


def build() -> dict:
	data = coffee()
	replay = {s["id"]: s for s in data["scenarios"]}["normal"]
	oee, ledger = replay["oee"], replay["oee"]["ledger"]
	start = END - timedelta(minutes=ledger["planned_minutes"])
	machines = [a["document"] for a in data["explorer"]["assets"] if a["document"]["doctype"] == "Machine"]
	period = {
		"name": "OEE-DEMO-0002",
		"machine": PACKAGING,
		"from_time": fmt(start),
		"to_time": fmt(END),
		"planned_minutes": ledger["planned_minutes"],
		"ideal_cycle_seconds": None,
		"run_minutes": ledger["run_minutes"],
		"planned_downtime_minutes": ledger["planned_downtime_minutes"],
		"unplanned_downtime_minutes": ledger["unplanned_downtime_minutes"],
		"unknown_minutes": ledger["unknown_minutes"],
		"coverage": oee["coverage"],
		"good_count": oee["good_count"],
		"scrap_count": oee["scrap_count"],
		"availability": oee["availability"],
		"performance": oee["performance"],
		"quality": oee["quality"],
		"oee": oee["oee"],
	}
	unknown_day = {
		**period,
		"name": "OEE-DEMO-0001",
		"from_time": fmt(END.replace(hour=0) - timedelta(days=1)),
		"to_time": fmt(END.replace(hour=0)),
		"planned_minutes": 1440,
		"run_minutes": 0,
		"planned_downtime_minutes": 0,
		"unplanned_downtime_minutes": 0,
		"unknown_minutes": 1440,
		"coverage": 0,
		"good_count": 0,
		"scrap_count": 0,
		"availability": 0,
		"performance": 0,
		"quality": 0,
		"oee": 0,
	}
	reasons = {
		"machine": PACKAGING,
		"since": fmt(start),
		"until": fmt(END),
		"total_minutes": ledger["planned_downtime_minutes"] + ledger["unplanned_downtime_minutes"],
		"unclassified_minutes": 0,
		"minutes_by_reason": {
			"DEMO-STOP": ledger["unplanned_downtime_minutes"],
			"DEMO-CHANGEOVER": ledger["planned_downtime_minutes"],
		},
	}
	floor = {
		"as_of": fmt(END),
		"total_machines": len(machines),
		"offset": 0,
		"next_offset": None,
		"machines": [
			{
				"name": m["name"],
				"title": m.get("title"),
				"status": "Idle" if m["name"] == PACKAGING else "Unknown",
				"last_event_at": fmt(END - timedelta(minutes=ledger["idle_minutes"]))
				if m["name"] == PACKAGING
				else None,
				"good": oee["good_count"] if m["name"] == PACKAGING else 0,
				"scrap": oee["scrap_count"] if m["name"] == PACKAGING else 0,
				"latest_oee": oee["oee"] if m["name"] == PACKAGING else None,
			}
			for m in machines
		],
		"downtime_by_machine": {PACKAGING: {"minutes": reasons["total_minutes"], "top_reason": "DEMO-STOP"}},
		"open_suggestions": [],
	}
	profile = {
		"machine": "DEMO-ASSET-ROASTING",
		"title": "Drum roaster and cooling tray",
		"machine_type": "Coffee drum roaster",
		"line": "DEMO-COFFEE",
		"status": "Unknown",
		"ecl_class": None,
		"ecl_rationale": None,
		"ecl": None,
		"rated": False,
		"name": None,
		"min_tier": None,
		"loa": None,
		"agent_role": "Not rated: rate the machine before tying an agent to it",
		"oversight": None,
		"human_oversight": None,
		"agents_allowed": False,
		"line_ecl": None,
		"line_unrated": [m["name"] for m in machines],
		"eligibility": {
			"tier": "baseline",
			"ecl": None,
			"eligible": False,
			"reason": "The machine has no ECL yet",
		},
	}
	manual = {
		"machine": "DEMO-ASSET-MANUAL-FILLING",
		"title": "Manual filling workstation",
		"status": "Unknown",
		"last_event_at": None,
		"counts_24h": {},
		"open_downtime": None,
		"latest_oee_period": None,
		"recent_states": [],
	}
	answers = {
		canonical("foames_list_oee_periods", {"machine": PACKAGING, "limit": 5}): [period, unknown_day],
		canonical(
			"foames_downtime_by_reason", {"machine": PACKAGING, "since": fmt(start), "until": fmt(END)}
		): reasons,
		canonical("foames_get_floor_snapshot", {}): floor,
		canonical(
			"foames_get_equipment_profile", {"machine": "DEMO-ASSET-ROASTING", "tier": "baseline"}
		): profile,
		canonical("foames_get_machine", {"machine": "DEMO-ASSET-MANUAL-FILLING"}): manual,
	}
	return {
		"format": RECORDING_FORMAT,
		"source": "synthetic fixture from examples/coffee (tests/make_fixture.py)",
		"initialize": {
			"protocolVersion": "2025-06-18",
			"serverInfo": {"name": "foames", "version": "fixture"},
			"instructions": INSTRUCTIONS,
		},
		"tools": [tool.to_mcp() for tool in TOOLS],
		"calls": {key: format_result(value) for key, value in answers.items()},
	}


if __name__ == "__main__":
	out = HERE / "fixtures" / "coffee-synthetic.json"
	out.write_text(json.dumps(build(), indent=1, sort_keys=True) + "\n", encoding="utf-8")
	print(out)
