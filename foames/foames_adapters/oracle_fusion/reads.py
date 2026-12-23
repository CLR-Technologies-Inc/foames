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

"""Read an Oracle Fusion SCM pod through its REST resources.

These methods only read — Fusion's REST API also accepts writes, but those are a
separate gated decision. They use the site's Oracle Fusion Settings: instance URL,
authentication (OAuth 2.0 client credentials or HTTP Basic), API version and CA
bundle. `query` arguments are Fusion `q` finder expressions, for example
`Status="Released" and ItemNumber="MTS-100"`.
"""

from __future__ import annotations

import frappe
from frappe import _

from foames.foames_adapters.oracle_fusion.rest import FusionError, q_clause

DOCTYPE = "Oracle Fusion Settings"
MAX_LIMIT = 1000


def _settings():
	frappe.has_permission(DOCTYPE, "read", throw=True)
	doc = frappe.get_cached_doc(DOCTYPE)
	if not doc.enabled or not (doc.instance_url or "").strip():
		frappe.throw(_("Enable Oracle Fusion Settings and set its instance URL first"))
	return doc


def _client():
	return _settings().client()


def _call(fn, *args, **kwargs):
	try:
		return fn(*args, **kwargs)
	except FusionError as e:
		frappe.throw(_("Fusion answered: {0}").format(str(e)))


def _query(query: str | None) -> str | None:
	"""A caller's `q` finder expression, trimmed; empty means no restriction."""
	text = (query or "").strip()
	return text or None


def _limit(limit: int | None) -> int:
	"""Clamp a caller's limit into [1, MAX_LIMIT]; None means the cap itself, so an
	omitted, zero or empty limit can never read a whole resource."""
	if limit is None:
		return MAX_LIMIT
	try:
		value = int(limit)
	except (TypeError, ValueError):
		frappe.throw(_("Limit must be a whole number"))
	return max(1, min(value, MAX_LIMIT))


# Items and discrete work orders are the objects a floor integration reads most; every
# resource on the pod is reachable through the same calls.


@frappe.whitelist()
def get_item(item_number: str, organization_code: str | None = None) -> dict | None:
	"""One inventory item by Item Number. Fusion keeps an item row per inventory
	organization, so pass `organization_code` when the number alone matches several."""
	query = q_clause("ItemNumber", item_number)
	if (organization_code or "").strip():
		query += " and " + q_clause("OrganizationCode", organization_code.strip())
	rows = _call(_client().find, "inventoryItems", query=query, limit=2)
	if len(rows) > 1:
		frappe.throw(
			_("More than one Fusion item has Item Number {0}; pass organization_code").format(item_number)
		)
	return rows[0] if rows else None


@frappe.whitelist()
def list_items(query: str | None = None, fields: str | None = None, limit: int | None = 100) -> list:
	"""Inventory items matching an optional `q` finder, for example
	`OrganizationCode="M1" and ItemNumber="MTS-100"`."""
	return _call(
		_client().collection,
		"inventoryItems",
		query=_query(query),
		fields=[name.strip() for name in (fields or "").split(",") if name.strip()] or None,
		limit=_limit(limit),
	)


@frappe.whitelist()
def get_work_order(work_order_number: str) -> dict | None:
	"""One discrete manufacturing work order by its Work Order Number."""
	rows = _call(_client().find, "workOrders", query=q_clause("WorkOrderNumber", work_order_number), limit=2)
	if len(rows) > 1:
		frappe.throw(_("More than one Fusion work order has number {0}").format(work_order_number))
	return rows[0] if rows else None


@frappe.whitelist()
def list_work_orders(query: str | None = None, fields: str | None = None, limit: int | None = 50) -> list:
	"""Discrete work orders matching an optional `q` finder, for example
	`Status="Released"`."""
	return _call(
		_client().collection,
		"workOrders",
		query=_query(query),
		fields=[name.strip() for name in (fields or "").split(",") if name.strip()] or None,
		limit=_limit(limit),
	)


@frappe.whitelist()
def list_work_order_operations(work_order_number: str, limit: int | None = 100) -> list:
	"""The operations of one discrete work order (its Job Cards in FoaMES terms)."""
	query = q_clause("WorkOrderNumber", work_order_number)
	return _call(_client().collection, "workOrderOperations", query=query, limit=_limit(limit))


@frappe.whitelist()
def get_work_order_operation(work_order_number: str, operation_sequence_number: str) -> dict | None:
	"""One work order operation by work order number and operation sequence number."""
	query = (
		q_clause("WorkOrderNumber", work_order_number)
		+ " and "
		+ q_clause("OperationSequenceNumber", operation_sequence_number)
	)
	rows = _call(_client().find, "workOrderOperations", query=query, limit=2)
	if len(rows) > 1:
		frappe.throw(
			_("More than one Fusion operation matches {0} operation {1}").format(
				work_order_number, operation_sequence_number
			)
		)
	return rows[0] if rows else None


def mcp_tools():
	"""The Oracle Fusion read tools for the MCP server (registered with `foames_mcp_tools`)."""
	from foames.foames_mcp.protocol import Tool

	base = "foames.foames_adapters.oracle_fusion.reads"

	def s(description, **extra):
		return {"type": "string", "description": description, **extra}

	def i(description, **extra):
		return {"type": "integer", "description": description, **extra}

	def schema(properties, required=None):
		out = {"type": "object", "properties": properties, "additionalProperties": False}
		if required:
			out["required"] = required
		return out

	query = s('Fusion q finder expression, for example Status="Released"')
	fields = s("Comma-separated Fusion field names to return")
	limit = i("Maximum records to return", minimum=1, maximum=MAX_LIMIT)
	return [
		Tool(
			name="foames_fusion_get_item",
			title="Get Fusion item",
			description="One Oracle Fusion inventory item by Item Number; organization_code disambiguates per-organization rows. Reads only.",
			method=f"{base}.get_item",
			input_schema=schema(
				{
					"item_number": s("Fusion Item Number"),
					"organization_code": s("Inventory Organization Code, when the item number is not unique"),
				},
				["item_number"],
			),
		),
		Tool(
			name="foames_fusion_list_items",
			title="List Fusion items",
			description="Oracle Fusion items matching an optional q finder. Reads only.",
			method=f"{base}.list_items",
			input_schema=schema({"query": query, "fields": fields, "limit": limit}),
		),
		Tool(
			name="foames_fusion_list_work_orders",
			title="List Fusion work orders",
			description="Oracle Fusion discrete work orders matching an optional q finder. Reads only.",
			method=f"{base}.list_work_orders",
			input_schema=schema({"query": query, "fields": fields, "limit": limit}),
		),
		Tool(
			name="foames_fusion_get_work_order_operation",
			title="Get Fusion work order operation",
			description="One Oracle Fusion work order operation (a Job Card) by work order and sequence number. Reads only.",
			method=f"{base}.get_work_order_operation",
			input_schema=schema(
				{
					"work_order_number": s("Fusion Work Order Number"),
					"operation_sequence_number": s("Operation Sequence Number"),
				},
				["work_order_number", "operation_sequence_number"],
			),
		),
	]
