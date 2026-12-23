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

"""Read an Acumatica instance through its contract-based REST API.

These methods only read — the contract also accepts writes and actions, but those are a
separate gated decision. They use the site's Acumatica Settings: instance URL, OAuth client
and user credentials (Password fields), contract endpoint and version, and optional
company. `filter` arguments are OData `$filter` expressions against the entity's fields,
as listed in the endpoint's `swagger.json`.
"""

from __future__ import annotations

import frappe
from frappe import _

from foames.foames_adapters.acumatica.rest import AcumaticaError, odata_quote, unwrap

DOCTYPE = "Acumatica Settings"
MAX_TOP = 1000
MANUFACTURING = "Manufacturing"


def _settings():
	frappe.has_permission(DOCTYPE, "read", throw=True)
	doc = frappe.get_cached_doc(DOCTYPE)
	if not doc.enabled or not (doc.instance_url or "").strip():
		frappe.throw(_("Enable Acumatica Settings and set its instance URL first"))
	return doc


def _client():
	return _settings().client()


def _call(fn, *args, **kwargs):
	try:
		return fn(*args, **kwargs)
	except AcumaticaError as e:
		frappe.throw(_("Acumatica answered: {0}").format(str(e)))


def _rows(data) -> list:
	if isinstance(data, list):
		return data
	if isinstance(data, dict) and isinstance(data.get("value"), list):
		return data["value"]
	return [data] if data else []


def _unwrapped(data) -> list | dict | None:
	"""Entity answers as plain values: rows unwrapped, a single-row answer as a dict."""
	if isinstance(data, list) or (isinstance(data, dict) and isinstance(data.get("value"), list)):
		return [unwrap(row) for row in _rows(data)]
	if data is None:
		return None
	return unwrap(data)


def _list(data) -> list:
	"""`_unwrapped` narrowed to a list for the methods that always answer rows."""
	out = _unwrapped(data)
	if out is None:
		return []
	return out if isinstance(out, list) else [out]


def _top(top: int | None) -> int | None:
	return max(1, min(int(top), MAX_TOP)) if top else None


# Items and warehouses live on the Default contract endpoint; manufacturing objects on the
# Manufacturing endpoint. The version is the one in Acumatica Settings.


@frappe.whitelist()
def get_stock_item(inventory_id: str) -> dict | None:
	"""One stock item by its Inventory ID."""
	rows = _call(_client().entity_by_keys, "StockItem", {"InventoryID": inventory_id}, endpoint=None)
	return rows[0] if rows else None


@frappe.whitelist()
def list_stock_items(
	odata_filter: str | None = None, select: str | None = None, top: int | None = 100
) -> list:
	"""Stock items matching an optional OData `$filter` (for example `InventoryCD eq 'AL-100'`)."""
	data = _call(_client().entity, "StockItem", odata_filter=odata_filter, select=select, top=_top(top))
	return _list(data)


@frappe.whitelist()
def get_warehouse(warehouse_id: str) -> dict | None:
	"""One warehouse by its Warehouse ID."""
	rows = _call(_client().entity_by_keys, "Warehouse", {"WarehouseID": warehouse_id})
	return rows[0] if rows else None


@frappe.whitelist()
def get_work_center(work_center_id: str) -> dict | None:
	"""One manufacturing work center by its Work Center ID."""
	rows = _call(
		_client().entity_by_keys,
		"WorkCenter",
		{"WorkCenterID": work_center_id},
		endpoint=MANUFACTURING,
	)
	return rows[0] if rows else None


@frappe.whitelist()
def list_production_orders(
	odata_filter: str | None = None, select: str | None = None, top: int | None = 50
) -> list:
	"""Production orders matching an optional OData `$filter`, for example
	`Status eq 'Open'` or `InventoryID eq 'FG-1'`."""
	data = _call(
		_client().entity,
		"ProductionOrder",
		endpoint=MANUFACTURING,
		odata_filter=odata_filter,
		select=select,
		top=_top(top),
	)
	return _list(data)


@frappe.whitelist()
def get_production_order(production_nbr: str, expand: str | None = None) -> dict | None:
	"""One production order by its Production Nbr, optionally with `$expand`ed children."""
	rows = _call(
		_client().entity_by_keys,
		"ProductionOrder",
		{"ProductionNbr": production_nbr},
		endpoint=MANUFACTURING,
		expand=expand,
	)
	return rows[0] if rows else None


@frappe.whitelist()
def get_production_order_detail(production_nbr: str) -> dict | None:
	"""One production order with its operations (`Operations` expansion)."""
	rows = _call(
		_client().entity_by_keys,
		"ProductionOrderDetail",
		{"ProductionNbr": production_nbr},
		endpoint=MANUFACTURING,
		expand="Operations",
	)
	return rows[0] if rows else None


@frappe.whitelist()
def get_operation(work_center_id: str, odata_filter: str | None = None, top: int | None = 50) -> list:
	"""Routing operations on one work center (Manufacturing `OrderOperationDetail`)."""
	clauses = [f"WorkCenter eq {odata_quote(work_center_id)}"]
	if odata_filter:
		clauses.append(f"({odata_filter})")
	data = _call(
		_client().entity,
		"OrderOperationDetail",
		endpoint=MANUFACTURING,
		odata_filter=" and ".join(clauses),
		top=_top(top),
	)
	return _list(data)


def mcp_tools():
	"""The Acumatica read tools for the MCP server (registered with `foames_mcp_tools`)."""
	from foames.foames_mcp.protocol import Tool

	base = "foames.foames_adapters.acumatica.reads"

	def s(description, **extra):
		return {"type": "string", "description": description, **extra}

	def i(description, **extra):
		return {"type": "integer", "description": description, **extra}

	def schema(properties, required=None):
		out = {"type": "object", "properties": properties, "additionalProperties": False}
		if required:
			out["required"] = required
		return out

	odata = s("OData $filter expression against the entity's fields, as in the endpoint's swagger.json")
	top = i("Maximum rows to return", minimum=1, maximum=MAX_TOP)
	return [
		Tool(
			name="foames_acumatica_get_stock_item",
			title="Get Acumatica stock item",
			description="One Acumatica stock item by Inventory ID. Reads only.",
			method=f"{base}.get_stock_item",
			input_schema=schema({"inventory_id": s("Acumatica Inventory ID")}, ["inventory_id"]),
		),
		Tool(
			name="foames_acumatica_list_stock_items",
			title="List Acumatica stock items",
			description="Acumatica stock items matching an optional OData filter. Reads only.",
			method=f"{base}.list_stock_items",
			input_schema=schema({"odata_filter": odata, "top": top}),
		),
		Tool(
			name="foames_acumatica_list_production_orders",
			title="List Acumatica production orders",
			description="Acumatica production orders matching an optional OData filter (Manufacturing endpoint). Reads only.",
			method=f"{base}.list_production_orders",
			input_schema=schema({"odata_filter": odata, "top": top}),
		),
		Tool(
			name="foames_acumatica_get_production_order_detail",
			title="Get Acumatica production order detail",
			description="One Acumatica production order with its operations. Reads only.",
			method=f"{base}.get_production_order_detail",
			input_schema=schema({"production_nbr": s("Acumatica Production Nbr")}, ["production_nbr"]),
		),
	]
