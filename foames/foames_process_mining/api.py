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

"""Process-mining API for the desk, for scripts and for external agents (for example over MCP).

Every single-log method takes either a saved Process Event Log name or a required bounded window
and optional source list for a live log. Results are plain dicts.
"""

from __future__ import annotations

import json

import frappe
from frappe import _

from foames.foames_kernel.access import require_read
from foames.foames_process_mining import comparison, conformance, discovery
from foames.foames_process_mining.access import get_readable_process_event_log
from foames.foames_process_mining.eventlog import EventLog, event_to_dict
from foames.foames_process_mining.extractors import (
	MAX_EVENTS,
	build_event_log,
	ensure_export_size,
	event_log_for_user,
)
from foames.foames_process_mining.isa95 import VOCABULARIES, to_isa95
from foames.foames_process_mining.ocel import to_ocel_json
from foames.foames_process_mining.xes import to_xes


def _log(event_log: str | None, since: str | None, until: str | None, sources: str | list | None) -> EventLog:
	frappe.has_permission("Process Event Log", "read", throw=True)
	if event_log:
		return event_log_for_user(_saved_log(event_log))
	return build_event_log(since, until, _list(sources), for_user=True)


def _saved_log(name: str) -> EventLog:
	"""Reject legacy oversized snapshots from metadata before fetching their JSON payload.

	Read access is checked first, so the size check never reveals a log the caller may not read."""
	require_read("Process Event Log", name)
	event_count = frappe.db.get_value("Process Event Log", name, "event_count")
	if event_count is not None and int(event_count or 0) > MAX_EVENTS:
		frappe.throw(_("Saved Process Event Log exceeds the analysis event limit"))
	return get_readable_process_event_log(name).load()


def _list(value: str | list | None) -> list | None:
	if isinstance(value, str):
		value = (
			json.loads(value) if value.startswith("[") else [v.strip() for v in value.split(",") if v.strip()]
		)
	return value or None


@frappe.whitelist()
def summary(
	event_log: str | None = None,
	since: str | None = None,
	until: str | None = None,
	sources: str | list | None = None,
) -> dict:
	return _log(event_log, since, until, sources).summary()


@frappe.whitelist()
def events(
	event_log: str | None = None,
	since: str | None = None,
	until: str | None = None,
	sources: str | list | None = None,
	limit: int = 1000,
) -> list[dict]:
	rows = _log(event_log, since, until, sources).events
	if limit:
		rows = rows[: int(limit)]
	return [event_to_dict(e) for e in rows]


@frappe.whitelist()
def discover(
	event_log: str | None = None,
	since: str | None = None,
	until: str | None = None,
	sources: str | list | None = None,
	min_edge_count: int = 1,
	dot: bool = False,
) -> dict:
	"""The directly-follows graph, variants, throughput, bottlenecks and rework for the log."""
	log = _log(event_log, since, until, sources)
	dfg = discovery.discover_dfg(log).filter(min_edge_count=int(min_edge_count))
	result = {
		"summary": log.summary(),
		"dfg": dfg.to_dict(),
		"variants": discovery.variant_table(log, limit=25),
		"throughput": discovery.throughput(log),
		"activities": discovery.activity_durations(log),
		"bottlenecks": discovery.bottlenecks(log),
		"rework": discovery.rework(log),
	}
	if frappe.utils.cint(dot):
		result["dot"] = dfg.to_dot()
	return result


@frappe.whitelist()
def compare_periods(
	baseline_event_log: str,
	after_event_log: str,
	baseline_since: str,
	baseline_until: str,
	after_since: str,
	after_until: str,
	start_activity: str,
	completion_activity: str,
	start_lifecycle: str = "start",
	cohort_attribute: str | None = None,
) -> dict:
	"""Read-only performance comparison of two saved, extracted logs and explicit windows.

	Both document permissions are checked before either event payload is loaded. On-the-fly
	extraction is deliberately not part of this method: the caller chooses saved snapshots whose
	extraction windows cover the requested observation windows.
	"""
	frappe.has_permission("Process Event Log", "read", throw=True)
	documents = [get_readable_process_event_log(name) for name in (baseline_event_log, after_event_log)]
	try:
		windows = (
			comparison.observation_window(baseline_since, baseline_until),
			comparison.observation_window(after_since, after_until),
		)
		for doc, window in zip(documents, windows, strict=True):
			if doc.status != "Extracted":
				frappe.throw(_("Both Process Event Logs must be extracted before comparison"))
			coverage = comparison.observation_window(doc.from_time, doc.to_time)
			if window[0] < coverage[0] or window[1] > coverage[1]:
				frappe.throw(
					_("Each observation window must be inside its saved event log's extraction window")
				)
		result = comparison.compare_periods(
			event_log_for_user(documents[0].load()),
			event_log_for_user(documents[1].load()),
			baseline_window=windows[0],
			after_window=windows[1],
			start_activity=start_activity,
			completion_activity=completion_activity,
			start_lifecycle=start_lifecycle,
			cohort_attribute=cohort_attribute,
		)
	except (TypeError, ValueError, OverflowError) as exc:
		frappe.throw(_("Invalid process comparison: {0}").format(str(exc)))
	result["event_logs"] = {"baseline": baseline_event_log, "after": after_event_log}
	return result


@frappe.whitelist()
def check_conformance(
	model: str | dict | list,
	event_log: str | None = None,
	since: str | None = None,
	until: str | None = None,
	sources: str | list | None = None,
	include_traces: bool = True,
) -> dict:
	"""Replay the log on a reference model.

	`model` is one of: a DFG dict as returned by `discover` (`{"edges": [...], ...}`), a JSON list
	of activity names for a strict sequence, or the name of a saved Process Event Log whose
	discovered graph is the reference."""
	log = _log(event_log, since, until, sources)
	reference = _model(model)
	report = conformance.check_conformance(log, reference)
	return {
		**report.to_dict(include_traces=frappe.utils.cint(include_traces)),
		"footprint": conformance.compare_footprints(reference, discovery.discover_dfg(log)),
	}


def _model(
	model: str | dict | list,
) -> discovery.DirectlyFollowsGraph:  # skipcq: TYP-003 — ends in frappe.throw, which raises
	if isinstance(model, str):
		text = model.strip()
		if text.startswith(("{", "[")):
			model = json.loads(text)
		else:
			frappe.has_permission("Process Event Log", "read", throw=True)
			return discovery.discover_dfg(event_log_for_user(_saved_log(text)))
	if isinstance(model, list):
		return conformance.model_from_sequence([str(step) for step in model])
	if isinstance(model, dict):
		return discovery.DirectlyFollowsGraph.from_dict(model)
	frappe.throw(_("The model must be a DFG dict, a list of activities or a Process Event Log name"))


@frappe.whitelist()
def export(  # skipcq: TYP-003 — ends in frappe.throw, which raises
	event_log: str | None = None,
	since: str | None = None,
	until: str | None = None,
	sources: str | list | None = None,
	fmt: str = "xes",
	vocabulary: str = "foames",
) -> str:
	"""The log as XES XML or OCEL 2.0 JSON text, for any external process-mining tool.

	`vocabulary="isa95"` names the event objects by their ISA-95 Part 2 object models
	(Equipment, MaterialLot, OperationsRequest, Person, ...) instead of FoaMES object types.
	"""
	vocabulary = (vocabulary or "foames").lower()
	if vocabulary not in VOCABULARIES:
		frappe.throw(_("Unknown vocabulary {0}; use {1}").format(vocabulary, " or ".join(VOCABULARIES)))
	log = _log(event_log, since, until, sources)
	if vocabulary == "isa95":
		log = to_isa95(log)
	fmt = (fmt or "xes").lower()
	if fmt == "xes":
		content = to_xes(log)
		ensure_export_size(content)
		return content
	if fmt in ("ocel", "ocel2", "json"):
		content = to_ocel_json(log)
		ensure_export_size(content)
		return content
	frappe.throw(_("Unknown format {0}; use xes or ocel").format(fmt))
