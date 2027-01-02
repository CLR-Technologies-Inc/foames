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

"""The coffee example's sample records, loaded into the demo site.

The public coffee replay (examples/coffee) already describes its assets, work instructions, farm
records and new-product introduction as FoaMES documents. `seed` inserts those same documents, so a
visitor who follows the replay can open each record in a working FoaMES. `refresh_replay` re-records
the packaging line's 90-minute window so it ends when the demo was last reset, which keeps the floor
view and OEE pages populated. Every record is fictional; see examples/coffee/README.md.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

# Insert order: each DocType after the records its Link fields name.
DOCTYPE_ORDER = (
	"Facility Zone",
	"Facility Asset",
	"Machine",
	"Work Instruction",
	"Crop Plan",
	"Crop Season",
	"Livestock Group",
	"Farm Transfer",
	"NPI Program",
	"Product Requirements Document",
	"Tech Transfer Package",
	"Validation Protocol",
)
PACKAGING_MACHINE = "DEMO-ASSET-PACKAGING"
REPLAY_SCENARIO = "normal"
EVENT_KEY_PREFIX = "demo-coffee-replay-"
# Names the replay's OEE Period apart from the ones the daily OEE job adds.
REPLAY_SHIFT = "Coffee demo replay"
# The replay's downtime: a planned changeover, then an unplanned stop.
PLANNED_REASON = "DEMO-CHANGEOVER"
UNPLANNED_REASON = "DEMO-STOP"
DOWNTIME_REASONS = (
	{
		"doctype": "Downtime Reason",
		"code": PLANNED_REASON,
		"title": "Planned changeover (demo)",
		"category": "Changeover",
		"counts_as_planned": 1,
	},
	{
		"doctype": "Downtime Reason",
		"code": UNPLANNED_REASON,
		"title": "Unplanned stop (demo)",
		"category": "Other",
		"counts_as_planned": 0,
	},
)
WORKSPACE = "Coffee Demo"
EXAMPLE_URL = "https://github.com/CLR-Technologies-Inc/foames/tree/main/examples/coffee"
WORKSPACE_DOCTYPES = (
	"Facility Zone",
	"Crop Season",
	"Livestock Group",
	"Farm Transfer",
	"Machine",
	"Work Instruction",
	"Machine Event",
	"Downtime Record",
	"NPI Program",
	"Validation Protocol",
)


# Pure part: no site needed ---------------------------------------------------------------------


def example_dir() -> Path:
	"""examples/coffee in the FoaMES checkout that the bench installed."""
	import foames

	return Path(foames.__file__).resolve().parents[1] / "examples" / "coffee"


def load_build(directory: Path | None = None):
	"""examples/coffee/build.py as a module. Loaded by path: a bare `import build` could find the
	unrelated PyPA `build` package in the bench's environment."""
	directory = directory or example_dir()
	for path in (str(directory), str(directory.parents[1])):
		if path not in sys.path:
			sys.path.insert(0, path)
	spec = importlib.util.spec_from_file_location("foames_coffee_build", directory / "build.py")
	if spec is None or spec.loader is None:
		raise ImportError(f"Cannot load {directory / 'build.py'}")
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


def coffee_records(data: dict) -> list[dict]:
	"""Every top-level document of the coffee explorer, in insert order, as independent copies."""
	explorer = data["explorer"]
	agriculture = explorer["agriculture"]
	npi = explorer["npi"]
	documents = [asset["document"] for asset in explorer["assets"]]
	documents += [instruction["document"] for instruction in explorer["work_instructions"]]
	documents += [
		agriculture["housing"],
		agriculture["plan"],
		agriculture["forage_plan"],
		agriculture["season"],
		agriculture["forage_season"],
		agriculture["livestock_group"],
		*agriculture["transfers"],
	]
	documents += [npi["program"], npi["requirements"], npi["transfer"], npi["validation"]]
	order = {doctype: position for position, doctype in enumerate(DOCTYPE_ORDER)}
	unknown = sorted({d["doctype"] for d in documents} - set(order))
	if unknown:
		raise ValueError(f"No insert order for {', '.join(unknown)}")
	seen = set()
	for document in documents:
		key = (document["doctype"], document["name"])
		if key in seen:
			raise ValueError(f"{key[0]} {key[1]} appears twice")
		seen.add(key)
	return [copy.deepcopy(d) for d in sorted(documents, key=lambda d: order[d["doctype"]])]


def as_frappe_values(document: dict) -> dict:
	"""`document` with JSON-shaped values (a GeoJSON boundary, a payload) as JSON text, the form
	Frappe stores in Geolocation and JSON fields. Child tables stay lists of row dicts."""
	values: dict = {}
	for key, value in document.items():
		if isinstance(value, dict):
			values[key] = json.dumps(value)
		elif isinstance(value, list) and all(isinstance(row, dict) for row in value):
			values[key] = [as_frappe_values(row) for row in value]
		else:
			values[key] = value
	return values


def scenario(data: dict, scenario_id: str = REPLAY_SCENARIO) -> dict:
	return {s["id"]: s for s in data["scenarios"]}[scenario_id]


def packaging_events(replay: dict, end: datetime, machine: str = PACKAGING_MACHINE) -> list[dict]:
	"""Machine Events that reproduce the replay's packaging window, ending at `end`.

	The states follow the replay's OEE ledger (running, then planned and unplanned downtime, then
	idle) and the counters are its running totals at the start and just before the end of the
	window, since an OEE period counts readings in [start, end).
	"""
	start, down_at, _, idle_at = replay_times(replay, end)
	last_reading = end - timedelta(seconds=1)
	rows = [
		{"event_type": "State", "timestamp": start, "state": "Running"},
		{"event_type": "State", "timestamp": down_at, "state": "Down"},
	]
	if replay["oee"]["ledger"]["idle_minutes"]:
		rows.append({"event_type": "State", "timestamp": idle_at, "state": "Idle"})
	for counter, readings in sorted(replay["counter_readings"].items()):
		rows.append(
			{"event_type": "Count", "timestamp": start, "counter_name": counter, "counter_value": readings[0]}
		)
		rows.append(
			{
				"event_type": "Count",
				"timestamp": last_reading,
				"counter_name": counter,
				"counter_value": readings[-1],
			}
		)
	rows.sort(key=lambda r: (r["timestamp"], r["event_type"] != "State"))
	return [
		{
			"doctype": "Machine Event",
			"machine": machine,
			"source": "Manual",
			"event_key": f"{EVENT_KEY_PREFIX}{index:02d}",
			"payload": json.dumps({"demo": "coffee replay", "scenario": replay["id"]}),
			**row,
		}
		for index, row in enumerate(rows, start=1)
	]


def replay_times(replay: dict, end: datetime) -> tuple[datetime, datetime, datetime, datetime]:
	"""(start, down, unplanned, idle): when the window starts, the planned changeover begins, the
	unplanned stop begins and the machine goes idle, for a window ending at `end`."""
	ledger = replay["oee"]["ledger"]
	start = end - timedelta(minutes=ledger["planned_minutes"])
	down_at = start + timedelta(minutes=ledger["run_minutes"])
	unplanned_at = down_at + timedelta(minutes=ledger["planned_downtime_minutes"])
	idle_at = unplanned_at + timedelta(minutes=ledger["unplanned_downtime_minutes"])
	return start, down_at, unplanned_at, idle_at


def packaging_downtime(replay: dict, end: datetime, machine: str = PACKAGING_MACHINE) -> list[dict]:
	"""The window's Downtime Records, classified: OEE counts a minute as planned only when a record
	with a planned reason covers it."""
	_, down_at, unplanned_at, idle_at = replay_times(replay, end)
	rows = [(down_at, unplanned_at, PLANNED_REASON), (unplanned_at, idle_at, UNPLANNED_REASON)]
	return [
		{
			"doctype": "Downtime Record",
			"machine": machine,
			"reason": reason,
			"source": "Manual",
			"start_time": a,
			"end_time": b,
			"notes": "Coffee demo replay",
		}
		for a, b, reason in rows
		if b > a
	]


def packaging_oee_period(replay: dict, end: datetime, machine: str = PACKAGING_MACHINE) -> dict:
	"""The stored OEE Period for the window, which the floor view and OEE Trend read."""
	start = replay_times(replay, end)[0]
	return {
		"doctype": "OEE Period",
		"machine": machine,
		"shift": REPLAY_SHIFT,
		"from_time": start,
		"to_time": end,
		"planned_minutes": replay["oee"]["ledger"]["planned_minutes"],
	}


def workspace_document() -> dict:
	"""A desk landing page that lists the coffee records."""
	blocks = [
		{
			"id": "coffee-header",
			"type": "header",
			"data": {"text": '<span class="h4"><b>Coffee: from land to cup</b></span>', "col": 12},
		},
		{
			"id": "coffee-intro",
			"type": "paragraph",
			"data": {
				"text": (
					"These records follow one fictional coffee lot from a teaching plot to a cup. "
					"Open any of them, change them, record a run: the demo resets to this state periodically."
				),
				"col": 12,
			},
		},
	]
	shortcuts = []
	for doctype in WORKSPACE_DOCTYPES:
		blocks.append(
			{
				"id": f"coffee-{doctype.lower().replace(' ', '-')}",
				"type": "shortcut",
				"data": {"shortcut_name": doctype, "col": 3},
			}
		)
		shortcuts.append({"type": "DocType", "link_to": doctype, "label": doctype, "doc_view": "List"})
	blocks.append(
		{
			"id": "coffee-example",
			"type": "shortcut",
			"data": {"shortcut_name": "About the coffee example", "col": 3},
		}
	)
	shortcuts.append({"type": "URL", "url": EXAMPLE_URL, "label": "About the coffee example"})
	return {
		"doctype": "Workspace",
		"name": WORKSPACE,
		"label": WORKSPACE,
		"title": WORKSPACE,
		"module": "FoaMES Demo",
		"public": 1,
		"sequence_id": 0,
		"content": json.dumps(blocks),
		"shortcuts": shortcuts,
	}


# Site part ----------------------------------------------------------------------------------------


def _insert(document: dict) -> bool:
	import frappe

	if frappe.db.exists(document["doctype"], document["name"]):
		return False
	doc = frappe.get_doc(as_frappe_values(document))
	# Links between the sample records are circular in places (a program names its requirements
	# and the requirements name the program); every target exists once the whole set is in.
	doc.insert(ignore_permissions=True, ignore_links=True, set_name=document["name"])
	return True


def refresh_replay(data: dict | None = None) -> int:
	"""Re-record the packaging window so it ends now. Returns the number of events recorded."""
	import frappe
	from frappe.utils import now_datetime

	data = data or load_build().build_data()
	replay = scenario(data)
	for reason in DOWNTIME_REASONS:
		if not frappe.db.exists("Downtime Reason", reason["code"]):
			frappe.get_doc(dict(reason)).insert(ignore_permissions=True)
	for doctype in ("Machine Event", "Downtime Record", "OEE Period"):
		frappe.db.delete(doctype, {"machine": PACKAGING_MACHINE})
	frappe.db.set_value("Machine", PACKAGING_MACHINE, "status", "Unknown", update_modified=False)
	end = now_datetime().replace(second=0, microsecond=0)
	events = packaging_events(replay, end)
	for event in events:
		frappe.get_doc(event).insert(ignore_permissions=True)
	# The state events open one unclassified stoppage; record it as its planned and unplanned parts.
	frappe.db.delete("Downtime Record", {"machine": PACKAGING_MACHINE})
	for record in packaging_downtime(replay, end):
		frappe.get_doc(record).insert(ignore_permissions=True)
	frappe.get_doc(packaging_oee_period(replay, end)).insert(ignore_permissions=True)
	frappe.db.commit()  # nosemgrep
	return len(events)


def seed() -> dict:
	"""Insert the coffee records, the landing page and the replayed packaging window, then apply
	the demo's guard rails. Safe to run again: existing records are left as they are."""
	import frappe

	from foames_demo import lockdown

	frappe.flags.foames_demo_setup = True
	try:
		data = load_build().build_data()
		inserted = [d["name"] for d in coffee_records(data) if _insert(d)]
		_insert(workspace_document())
		events = refresh_replay(data)
	finally:
		frappe.flags.foames_demo_setup = False
	lockdown.apply()
	frappe.db.commit()  # nosemgrep
	summary = {"records": len(inserted), "machine_events": events}
	print(json.dumps(summary))
	return summary
