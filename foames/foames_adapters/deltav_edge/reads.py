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

"""Read a DeltaV Edge node through its REST API: graph entities, parameter values, history,
alarms and events, batch events.

These methods only read — the Edge API has no write surface — so they run whatever the site's
read-only mode says. They use the site's DeltaV Edge Settings: its Edge URL, credentials and
system name. The endpoints and parameters are in `rest.py`.
"""

from __future__ import annotations

import frappe
from frappe import _

from foames.foames_adapters.deltav_edge.rest import AGGREGATIONS, EdgeError

DOCTYPE = "DeltaV Edge Settings"
MAX_PAGE = 10000


def _settings():
	frappe.has_permission(DOCTYPE, "read", throw=True)
	doc = frappe.get_cached_doc(DOCTYPE)
	if not doc.enabled or not doc.edge_url:
		frappe.throw(_("Enable DeltaV Edge Settings and set its Edge URL first"))
	return doc


def _client():
	return _settings().client()


def _target_path(target: str) -> str:
	"""`target` is an entity id or a path; a path gets the system name prepended when missing."""
	target = (target or "").strip()
	if not target:
		frappe.throw(_("A DeltaV Edge target (entity id or path) is required"))
	if target.isdigit():
		return target
	system = (_settings().system_name or "").strip()
	if system and not target.startswith(system + "/"):
		target = f"{system}/{target}"
	return target


def _call(fn, *args, **kwargs):
	try:
		return fn(*args, **kwargs)
	except EdgeError as e:
		frappe.throw(_("DeltaV Edge answered: {0}").format(str(e)))


@frappe.whitelist()
def get_entity(target: str) -> dict | None:
	"""One graph entity by entity id or `{system}/{path}`: its properties and relationships."""
	target = _target_path(target)
	client = _client()
	if target.isdigit():
		return _call(client.graph, entity_id=target)
	return _call(client.graph, path=target)


@frappe.whitelist()
def get_parameter_value(target: str, field: str = "CV") -> dict | None:
	"""The current runtime fields of one parameter: `target` is the parameter's entity id or
	path, `field` a comma list such as `CV,ST` (default CV)."""
	client = _client()
	target = _target_path(target)
	if target.isdigit():
		return _call(client.graph, entity_id=target, properties=field)
	return _call(client.graph, path=target, properties=field)


@frappe.whitelist()
def get_history(
	target: str,
	field: str | None = None,
	start_time: str | None = None,
	end_time: str | None = None,
	aggregation: str | None = None,
	interval: int | None = None,
):
	"""Cached values of a parameter field over a window. `target` is the parameter's entity id
	or `{system}/{path}`; with a path target `field` joins it with a dot (for example PV.CV).
	Times are ISO-8601; aggregation is one of the Edge functions (Average, TimeAverage, ...)."""
	client = _client()
	target = _target_path(target)
	return _call(
		client.history,
		target=target,
		field=field,
		start_time=start_time,
		end_time=end_time,
		aggregation=aggregation,
		interval=interval,
	)


@frappe.whitelist()
def list_alarms(
	start_time: str | None = None,
	end_time: str | None = None,
	level: str | None = None,
	module: str | None = None,
	page_size: int = 100,
	page: int = 1,
):
	"""Cached alarms and events, newest window first. `level` and `module` filter on the Edge's
	own properties (for example Critical,Warning or PID-111)."""
	filters = {k: v for k, v in (("Level", level), ("module", module)) if v}
	return _call(
		_client().alarms,
		start_time=start_time,
		end_time=end_time,
		page_size=min(max(int(page_size or 100), 1), MAX_PAGE),
		page=max(int(page or 1), 1),
		filters=filters or None,
	)


@frappe.whitelist()
def list_batch_events(
	start_time: str | None = None,
	end_time: str | None = None,
	page_size: int = 100,
	page: int = 1,
):
	"""Cached batch events from the Edge, paged like the alarms feed."""
	return _call(
		_client().batch_events,
		start_time=start_time,
		end_time=end_time,
		page_size=min(max(int(page_size or 100), 1), MAX_PAGE),
		page=max(int(page or 1), 1),
	)


def mcp_tools():
	"""The DeltaV Edge read tools for the MCP server (registered with the `foames_mcp_tools` hook)."""
	from foames.foames_mcp.protocol import Tool

	base = "foames.foames_adapters.deltav_edge.reads"

	def s(description, **extra):
		return {"type": "string", "description": description, **extra}

	def i(description, **extra):
		return {"type": "integer", "description": description, **extra}

	def schema(properties, required=None):
		out = {"type": "object", "properties": properties, "additionalProperties": False}
		if required:
			out["required"] = required
		return out

	target = s(
		"DeltaV Edge entity id (digits) or path (AREA/MODULE/FUNCTION_BLOCK/PARAMETER); the system name is added when missing"
	)
	iso = s("ISO-8601 timestamp, for example 2026-01-31T00:00:00Z")
	page_size = i("Records per page (Edge PS)", minimum=1, maximum=MAX_PAGE)
	page = i("Page number (Edge PN)", minimum=1)
	return [
		Tool(
			name="foames_deltav_edge_get_entity",
			title="Get DeltaV Edge entity",
			description="One entity from the DeltaV Edge control hierarchy (control module, function block, parameter, area, equipment, batch operation) with its properties and relationships. Reads only.",
			method=f"{base}.get_entity",
			input_schema=schema({"target": target}, ["target"]),
		),
		Tool(
			name="foames_deltav_edge_get_parameter_value",
			title="Get DeltaV Edge parameter value",
			description="Current runtime fields of one DeltaV parameter (default CV, the current value; ST is the status). Reads only.",
			method=f"{base}.get_parameter_value",
			input_schema=schema(
				{"target": target, "field": s("Comma-separated fields, default CV")}, ["target"]
			),
		),
		Tool(
			name="foames_deltav_edge_get_history",
			title="Get DeltaV Edge parameter history",
			description="Cached historical values of a DeltaV parameter field over a time window, optionally aggregated (Average, TimeAverage, Minimum, Maximum, ...). Reads only.",
			method=f"{base}.get_history",
			input_schema=schema(
				{
					"target": target,
					"field": s("Parameter field, for example PV.CV on a path target"),
					"start_time": iso,
					"end_time": iso,
					"aggregation": s("Aggregation function", enum=list(AGGREGATIONS)),
					"interval": i("Aggregation interval in seconds"),
				},
				["target"],
			),
		),
		Tool(
			name="foames_deltav_edge_list_alarms",
			title="List DeltaV Edge alarms and events",
			description="Cached DeltaV alarms and events over a time window, filterable by level and module, paged. Reads only.",
			method=f"{base}.list_alarms",
			input_schema=schema(
				{
					"start_time": iso,
					"end_time": iso,
					"level": s("Alarm level filter, for example Critical,Warning"),
					"module": s("Module name filter, for example PID-111"),
					"page_size": page_size,
					"page": page,
				}
			),
		),
		Tool(
			name="foames_deltav_edge_list_batch_events",
			title="List DeltaV Edge batch events",
			description="Cached DeltaV batch events over a time window, paged. Reads only.",
			method=f"{base}.list_batch_events",
			input_schema=schema({"start_time": iso, "end_time": iso, "page_size": page_size, "page": page}),
		),
	]
