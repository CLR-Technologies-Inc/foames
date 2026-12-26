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

"""Read a Fiix tenant through its CMMS API: ping, object finds and lookups by id.

These methods only read — the API's Add/Change/Remove requests are deliberately not exposed —
so they run whatever the site's read-only mode says. They use the site's Fiix Settings: its
base URL and API keys. The request shapes are in `client.py`.
"""

from __future__ import annotations

import frappe
from frappe import _

from foames.foames_adapters.fiix.client import FiixError

DOCTYPE = "Fiix Settings"
MAX_OBJECTS = 1000

# Friendly names for the Fiix object classes the reads expose, with the fields a listing
# usually wants. Class names are the published API object names; a site can pass any other
# published class name as `object` too — the whitelist exists to give the common ones short
# names and sane defaults, not to fence the API.
OBJECTS = {
	"asset": {
		"class_name": "Asset",
		"fields": "id, strName, strCode, strDescription, intKind, intAssetLocationID, intSiteID",
	},
	"location": {
		"class_name": "Asset",
		"fields": "id, strName, strCode, strDescription, intKind, intAssetLocationID, intSiteID",
	},
	"asset_category": {"class_name": "AssetCategory", "fields": "id, strName, intSysCode"},
	"asset_offline_tracker": {"class_name": "AssetOfflineTracker", "fields": "id, intAssetID"},
	"work_order": {
		"class_name": "WorkOrder",
		"fields": "id, strNameUserGuest, strCode, strDescription, intWorkOrderStatusID, intSiteID",
	},
	"work_order_task": {"class_name": "WorkOrderTask", "fields": "id, intAssetID, strDescription"},
	"work_order_status": {"class_name": "WorkOrderStatus", "fields": "id, strName"},
	"meter_reading": {"class_name": "MeterReading", "fields": "id, intAssetID, intWorkOrderID"},
	"purchase_order": {"class_name": "PurchaseOrder", "fields": "id, intPurchaseOrderStatusID, intSiteID"},
	"stock": {"class_name": "Stock", "fields": "id, intAssetID"},
	"user": {"class_name": "User", "fields": "id"},
	"account": {"class_name": "Account", "fields": "id, strName"},
	"business": {"class_name": "Business", "fields": "id, strName"},
	"maintenance_type": {"class_name": "MaintenanceType", "fields": "id, strName"},
	"priority": {"class_name": "Priority", "fields": "id, strName"},
	"move": {"class_name": "Move", "fields": "id"},
}


def _settings():
	frappe.has_permission(DOCTYPE, "read", throw=True)
	doc = frappe.get_cached_doc(DOCTYPE)
	if not doc.enabled or not doc.base_url:
		frappe.throw(_("Enable Fiix Settings and set its base URL first"))
	return doc


def _client():
	return _settings().client()


def _class_name(object_name: str) -> str:
	"""The Fiix class for a friendly name or a raw class name. Unknown names pass through
	unchanged so a published class the table does not list still works."""
	entry = OBJECTS.get((object_name or "").strip().lower())
	return entry["class_name"] if entry else (object_name or "").strip()


def _call(fn, *args, **kwargs):
	try:
		return fn(*args, **kwargs)
	except FiixError as e:
		frappe.throw(_("Fiix answered: {0}").format(str(e)))


def _check_filters(filters) -> list | None:
	"""A list of {"ql": "field = ?", "parameters": [...]} filters, the shape Fiix's FindFilter
	takes. Each ql must be a non-empty string; parameters default to an empty list."""
	if not filters:
		return None
	if not isinstance(filters, (list, tuple)):
		frappe.throw(_("filters must be a list of {{ql, parameters}} objects"))
	clean = []
	for entry in filters:
		if not isinstance(entry, dict) or not str(entry.get("ql") or "").strip():
			frappe.throw(_("each filter needs a ql string"))
		parameters = entry.get("parameters") or []
		if not isinstance(parameters, (list, tuple)):
			frappe.throw(_("filter parameters must be a list"))
		clean.append({"ql": str(entry["ql"]).strip(), "parameters": list(parameters)})
	return clean or None


@frappe.whitelist()
def ping() -> dict:
	"""Prove the tenant, keys and signature: reads one Asset row."""
	return {"reachable": True, "sample": _call(_client().ping)}


@frappe.whitelist()
def list_objects(
	object_name: str,
	fields: str | None = None,
	filters: str | list | None = None,
	order_by: str | None = None,
	start_index: int = 0,
	max_objects: int = 100,
) -> list:
	"""One page of Fiix objects. `object_name` is a friendly name (asset, work_order, user, ...) or
	a published Fiix class name. `filters` is a JSON string or list of {ql, parameters}; `fields`
	is the comma-separated Fiix field list. Reads only."""
	class_name = _class_name(object_name)
	if not class_name:
		frappe.throw(_("An object name is required"))
	parsed_filters = _check_filters(_parse_filters(filters))
	entry = OBJECTS.get((object_name or "").strip().lower()) or {}
	return _call(
		_client().find,
		class_name,
		fields=fields or entry.get("fields"),
		filters=parsed_filters,
		order_by=order_by,
		start_index=start_index,
		max_objects=min(max(int(max_objects or 100), 1), MAX_OBJECTS),
	)


@frappe.whitelist()
def get_object(object_name: str, object_id: int | str) -> dict | None:
	"""One Fiix object by its numeric id."""
	class_name = _class_name(object_name)
	if not class_name:
		frappe.throw(_("An object name is required"))
	try:
		object_id = int(object_id)
	except (TypeError, ValueError):
		frappe.throw(_("The object id must be a number"))
	entry = OBJECTS.get((object_name or "").strip().lower()) or {}
	return _call(_client().find_by_id, class_name, object_id, fields=entry.get("fields"))


def _parse_filters(filters):
	"""`filters` may arrive as a JSON string from the desk or a list from the MCP tool."""
	if isinstance(filters, str):
		if not filters.strip():
			return None
		try:
			import json

			return json.loads(filters)
		except ValueError:
			frappe.throw(_("filters must be a JSON list of {{ql, parameters}} objects"))
	return filters


def mcp_tools():
	"""The Fiix read tools for the MCP server (registered with the `foames_mcp_tools` hook)."""
	from foames.foames_mcp.protocol import Tool

	base = "foames.foames_adapters.fiix.reads"

	def s(description, **extra):
		return {"type": "string", "description": description, **extra}

	def i(description, **extra):
		return {"type": "integer", "description": description, **extra}

	def schema(properties, required=None):
		out = {"type": "object", "properties": properties, "additionalProperties": False}
		if required:
			out["required"] = required
		return out

	obj = s(
		"Fiix object: a friendly name (asset, location, work_order, work_order_task, meter_reading, purchase_order, stock, user, account, business, maintenance_type, priority, move, asset_category, asset_offline_tracker, work_order_status) or a published Fiix class name"
	)
	filters = {
		"type": "array",
		"description": 'Fiix FindFilter list: objects with a ql string (for example "intAssetID = ?") and parameters',
		"items": {
			"type": "object",
			"properties": {
				"ql": {"type": "string"},
				"parameters": {"type": "array", "items": {}},
			},
			"required": ["ql"],
		},
	}
	return [
		Tool(
			name="foames_fiix_ping",
			title="Ping Fiix",
			description="Check the Fiix tenant, API keys and signature by reading one Asset row. Reads only.",
			method=f"{base}.ping",
			input_schema=schema({}),
		),
		Tool(
			name="foames_fiix_list_objects",
			title="List Fiix objects",
			description="One page of Fiix objects (assets, work orders, users, meter readings, purchase orders, stock and more) with optional Fiix filters. Reads only.",
			method=f"{base}.list_objects",
			input_schema=schema(
				{
					"object_name": obj,
					"fields": s("Comma-separated Fiix fields; defaults to the object's usual set"),
					"filters": filters,
					"order_by": s("Fiix orderBy field"),
					"start_index": i("Result offset", minimum=0),
					"max_objects": i("Page size", minimum=1, maximum=MAX_OBJECTS),
				},
				["object_name"],
			),
		),
		Tool(
			name="foames_fiix_get_object",
			title="Get Fiix object",
			description="One Fiix object by its numeric id. Reads only.",
			method=f"{base}.get_object",
			input_schema=schema(
				{"object_name": obj, "object_id": i("The object's numeric id")},
				["object_name", "object_id"],
			),
		),
	]
