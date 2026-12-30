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

"""Read an Odoo database through its External JSON-2 API.

These methods only read (`search_read`, `read`, `search`) — the same API accepts writes,
but those are a separate gated decision. They use the site's Odoo Settings: instance URL,
database name and API key (a Password field). `domain` arguments are Odoo domain clauses
as a JSON list, for example `[["name","ilike","%bolt%"]]`.
"""

from __future__ import annotations

import json

import frappe
from frappe import _

from foames.foames_adapters.odoo.rest import OdooError

DOCTYPE = "Odoo Settings"
MAX_LIMIT = 1000


def _settings():
	frappe.has_permission(DOCTYPE, "read", throw=True)
	doc = frappe.get_cached_doc(DOCTYPE)
	if not doc.enabled or not (doc.instance_url or "").strip():
		frappe.throw(_("Enable Odoo Settings and set its instance URL first"))
	return doc


def _client():
	return _settings().client()


def _call(fn, *args, **kwargs):
	try:
		return fn(*args, **kwargs)
	except OdooError as e:
		frappe.throw(_("Odoo answered: {0}").format(str(e)))


def _domain(domain: str | None) -> list:
	"""A JSON-encoded Odoo domain from a caller; empty means no restriction."""
	text = (domain or "").strip()
	if not text:
		return []
	try:
		parsed = json.loads(text)
	except ValueError:
		frappe.throw(_('Domain must be a JSON list of clauses, for example [["name","ilike","%bolt%"]]'))
	if not isinstance(parsed, list):
		frappe.throw(_("Domain must be a JSON list of clauses"))
	return parsed


def _limit(limit: int | None) -> int:
	"""Clamp a caller's limit into [1, MAX_LIMIT]; None means the cap itself, so an
	omitted, zero or empty limit can never read the whole table."""
	if limit is None:
		return MAX_LIMIT
	try:
		value = int(limit)
	except (TypeError, ValueError):
		frappe.throw(_("Limit must be a whole number"))
	return max(1, min(value, MAX_LIMIT))


def _eq(field: str, value: str) -> list:
	return [[field, "=", value]]


# Products, stock locations, work centers and manufacturing orders are the objects a floor
# integration reads most; every model on the instance is reachable through the same calls.


@frappe.whitelist()
def get_product(default_code: str) -> dict | None:
	"""One product by its Internal Reference (`default_code`)."""
	rows = _call(
		_client().search_read,
		"product.product",
		domain=_eq("default_code", default_code),
		limit=2,
	)
	if len(rows) > 1:
		frappe.throw(_("More than one Odoo product has Internal Reference {0}").format(default_code))
	return rows[0] if rows else None


@frappe.whitelist()
def list_products(domain: str | None = None, limit: int | None = 100) -> list:
	"""Products matching an optional Odoo domain."""
	return _call(_client().search_read, "product.product", domain=_domain(domain), limit=_limit(limit))


@frappe.whitelist()
def get_stock_location(complete_name: str) -> dict | None:
	"""One internal stock location by its complete name (for example WH/Stock/Shelf 1)."""
	rows = _call(
		_client().search_read,
		"stock.location",
		domain=[["usage", "=", "internal"], ["complete_name", "=", complete_name]],
		limit=1,
	)
	return rows[0] if rows else None


@frappe.whitelist()
def get_workcenter(name: str) -> dict | None:
	"""One manufacturing work center by name."""
	rows = _call(_client().search_read, "mrp.workcenter", domain=_eq("name", name), limit=1)
	return rows[0] if rows else None


@frappe.whitelist()
def list_manufacturing_orders(
	domain: str | None = None, limit: int | None = 50, order: str | None = None
) -> list:
	"""Manufacturing orders (`mrp.production`) matching an optional Odoo domain."""
	return _call(
		_client().search_read,
		"mrp.production",
		domain=_domain(domain),
		limit=_limit(limit),
		order=order,
	)


@frappe.whitelist()
def get_manufacturing_order(name: str) -> dict | None:
	"""One manufacturing order by name."""
	rows = _call(_client().search_read, "mrp.production", domain=_eq("name", name), limit=1)
	return rows[0] if rows else None


@frappe.whitelist()
def get_workorder(name: str) -> dict | None:
	"""One work order (`mrp.workorder`, a Job Card) by its database id, or by name when the
	name is unique. A work order's name is its operation name, so one shared by several
	manufacturing orders is refused rather than guessed."""
	text = str(name or "").strip()
	if text.isdigit():
		# A digit-only value may be an id or a numeric name; match either, and refuse when
		# the two name different work orders.
		domain = ["|", ["id", "=", int(text)], ["name", "=", text]]
	else:
		domain = _eq("name", text)
	rows = _call(_client().search_read, "mrp.workorder", domain=domain, limit=2)
	if len(rows) > 1:
		frappe.throw(_("More than one Odoo work order matches {0}; pass its id").format(text))
	return rows[0] if rows else None


def mcp_tools():
	"""The Odoo read tools for the MCP server (registered with `foames_mcp_tools`)."""
	from foames.foames_mcp.protocol import Tool

	base = "foames.foames_adapters.odoo.reads"

	def s(description, **extra):
		return {"type": "string", "description": description, **extra}

	def i(description, **extra):
		return {"type": "integer", "description": description, **extra}

	def schema(properties, required=None):
		out = {"type": "object", "properties": properties, "additionalProperties": False}
		if required:
			out["required"] = required
		return out

	domain = s('Odoo domain as a JSON list, for example [["name","ilike","%bolt%"]]')
	limit = i("Maximum records to return", minimum=1, maximum=MAX_LIMIT)
	return [
		Tool(
			name="foames_odoo_get_product",
			title="Get Odoo product",
			description="One Odoo product by its Internal Reference (default_code). Reads only.",
			method=f"{base}.get_product",
			input_schema=schema({"default_code": s("Odoo Internal Reference")}, ["default_code"]),
		),
		Tool(
			name="foames_odoo_list_products",
			title="List Odoo products",
			description="Odoo products matching an optional domain. Reads only.",
			method=f"{base}.list_products",
			input_schema=schema({"domain": domain, "limit": limit}),
		),
		Tool(
			name="foames_odoo_list_manufacturing_orders",
			title="List Odoo manufacturing orders",
			description="Odoo manufacturing orders (mrp.production) matching an optional domain. Reads only.",
			method=f"{base}.list_manufacturing_orders",
			input_schema=schema(
				{
					"domain": domain,
					"limit": limit,
					"order": s("Odoo order clause, for example date_start desc"),
				}
			),
		),
		Tool(
			name="foames_odoo_get_workorder",
			title="Get Odoo work order",
			description="One Odoo work order (mrp.workorder) by id, or by name when the name is unique. Reads only.",
			method=f"{base}.get_workorder",
			input_schema=schema({"name": s("Odoo work order id, or a unique work order name")}, ["name"]),
		),
	]
