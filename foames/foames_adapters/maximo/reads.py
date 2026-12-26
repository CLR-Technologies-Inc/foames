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

"""Read a Maximo server through its REST/JSON (OSLC) API: ping, object-structure listings,
filtered collections and member lookups.

These methods only read — POST/PUT/DELETE are deliberately not exposed — so they run
whatever the site's read-only mode says. They use the site's Maximo Settings: its base URL,
authentication and optional CA bundle. The request shapes are in `client.py`.
"""

from __future__ import annotations

import frappe
from frappe import _

from foames.foames_adapters.maximo.client import MaximoError

DOCTYPE = "Maximo Settings"
MAX_PAGE_SIZE = 1000

# Friendly names for the object structures the reads expose, with the attributes a listing
# usually wants. Names are the MXAPI* structures IBM publishes; a site can pass any other
# API-enabled structure name as `object_name` too — the table gives the common ones short
# names, it does not fence the API. Select lists only attributes IBM documents for each
# structure; a site whose structure differs can pass its own `select`.
OBJECTS = {
	"asset": {"os_name": "mxapiasset", "select": "assetnum,description,status,location"},
	"item": {"os_name": "mxapiitem", "select": "itemnum,description,orderitemnum"},
	"location": {"os_name": "mxapioperloc", "select": "location,description,status"},
	"person": {"os_name": "mxapiperson", "select": "personid,displayname,person.type"},
	"work_order": {"os_name": "mxapiwodetail", "select": "wonum,description,status,assetnum"},
	"work_order_header": {"os_name": "mxapiwo", "select": "wonum,description,status,assetnum"},
	"service_request": {"os_name": "mxapisr", "select": "ticketid,description,status"},
	"purchase_order": {"os_name": "mxapipo", "select": "ponum,description,status,vendor"},
	"inventory_balance": {"os_name": "mxapiinvbal", "select": "itemnum,siteid,balance"},
	"inventory": {"os_name": "mxapiinventory", "select": "itemnum,siteid,curbal"},
	"meter": {"os_name": "mxapimeter", "select": "metername,description,assetnum"},
}


def _settings():
	frappe.has_permission(DOCTYPE, "read", throw=True)
	doc = frappe.get_cached_doc(DOCTYPE)
	if not doc.enabled or not doc.base_url:
		frappe.throw(_("Enable Maximo Settings and set its base URL first"))
	return doc


def _client():
	return _settings().client()


def _os_name(object_name: str) -> str:
	"""The object structure for a friendly name or a raw OS name. Unknown names pass through
	unchanged so a structure the table does not list still works."""
	entry = OBJECTS.get((object_name or "").strip().lower())
	return entry["os_name"] if entry else (object_name or "").strip()


def _call(fn, *args, **kwargs):
	try:
		return fn(*args, **kwargs)
	except MaximoError as e:
		frappe.throw(_("Maximo answered: {0}").format(str(e)))


@frappe.whitelist()
def ping() -> dict:
	"""Prove the server, credentials and object-structure access: reads one Asset row."""
	return {"reachable": True, "sample": _call(_client().ping)}


@frappe.whitelist()
def list_object_structures() -> list:
	"""The names of the object structures this server exposes through the OSLC API."""
	return _call(_client().object_structures)


@frappe.whitelist()
def list_objects(
	object_name: str,
	select: str | None = None,
	where: str | None = None,
	order_by: str | None = None,
	page_size: int = 100,
	page: int = 1,
) -> dict:
	"""One page of a Maximo object structure. `object_name` is a friendly name (asset,
	work_order, item, ...) or an API-enabled structure name. `where`/`order_by` are Maximo's
	oslc.where/oslc.orderBy strings; `select` is the oslc.select attribute list. Reads only."""
	os_name = _os_name(object_name)
	if not os_name:
		frappe.throw(_("An object name is required"))
	entry = OBJECTS.get((object_name or "").strip().lower()) or {}
	members, info = _call(
		_client().find,
		os_name,
		select=select or entry.get("select"),
		where=where,
		order_by=order_by,
		page_size=min(max(int(page_size or 100), 1), MAX_PAGE_SIZE),
		page=max(int(page or 1), 1),
	)
	return {"members": members, "response_info": info}


@frappe.whitelist()
def get_object(object_name: str, where: str) -> dict | None:
	"""The first record of a Maximo object structure matching an oslc.where clause, for
	example `assetnum = 'PUMP-101'`. Reads only."""
	os_name = _os_name(object_name)
	if not os_name:
		frappe.throw(_("An object name is required"))
	if not (where or "").strip():
		frappe.throw(_("A where clause is required"))
	return _call(_client().find_one, os_name, where.strip(), select=None)


def mcp_tools():
	"""The Maximo read tools for the MCP server (registered with the `foames_mcp_tools` hook)."""
	from foames.foames_mcp.protocol import Tool

	base = "foames.foames_adapters.maximo.reads"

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
		"Maximo object: a friendly name (asset, item, location, person, work_order, work_order_header, service_request, purchase_order, inventory_balance, inventory, meter) or an API-enabled object structure name such as mxapiasset"
	)
	return [
		Tool(
			name="foames_maximo_ping",
			title="Ping Maximo",
			description="Check the Maximo server, credentials and object-structure access by reading one Asset row. Reads only.",
			method=f"{base}.ping",
			input_schema=schema({}),
		),
		Tool(
			name="foames_maximo_list_object_structures",
			title="List Maximo object structures",
			description="The names of the object structures the Maximo server exposes through its OSLC API. Reads only.",
			method=f"{base}.list_object_structures",
			input_schema=schema({}),
		),
		Tool(
			name="foames_maximo_list_objects",
			title="List Maximo objects",
			description="One page of a Maximo object structure with optional oslc.where/oslc.select/oslc.orderBy filters. Reads only.",
			method=f"{base}.list_objects",
			input_schema=schema(
				{
					"object_name": obj,
					"select": s("oslc.select attribute list; defaults to the object's usual set"),
					"where": s("oslc.where clause, for example \"status = 'OPERATING'\""),
					"order_by": s("oslc.orderBy clause"),
					"page_size": i("Records per page", minimum=1, maximum=MAX_PAGE_SIZE),
					"page": i("Page number", minimum=1),
				},
				["object_name"],
			),
		),
		Tool(
			name="foames_maximo_get_object",
			title="Get Maximo object",
			description="The first record of a Maximo object structure matching an oslc.where clause. Reads only.",
			method=f"{base}.get_object",
			input_schema=schema(
				{"object_name": obj, "where": s("oslc.where clause")}, ["object_name", "where"]
			),
		),
	]
