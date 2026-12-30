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


def _query(query: str | None, spec=None) -> str | None:
	"""A caller's `q` finder expression, trimmed, ANDed with the mapping's `extra_q` so a
	collection read keeps the same site restriction a lookup does. Empty means none."""
	parts = [p for p in ((query or "").strip(), (getattr(spec, "extra_q", "") or "").strip()) if p]
	if len(parts) == 2:
		return f"({parts[0]}) and ({parts[1]})"
	return parts[0] if parts else None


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


def _spec(reference_type: str):
	"""The configured EntitySpec for a kernel reference type (defaults plus the site's
	Entity Mapping rows), so reads follow the same resources and key fields that
	External Reference resolution does."""
	return _settings().entity_specs()[reference_type]


def _keyed_rows(spec, values: dict, resource: str | None = None) -> list:
	"""Rows of `spec`'s resource (or `resource`, for a child path) matching whichever of
	the spec's key fields `values` covers, plus the spec's `extra_q`. Throws when no
	key field has a value, and the caller checks the count: Fusion keeps a row per
	organization, so one match is not guaranteed."""
	clauses = [q_clause(name, values[name]) for name in spec.key_fields if (values.get(name) or "").strip()]
	if not clauses:
		frappe.throw(_("The {0} mapping's key fields are not covered by these arguments").format(spec.entity))
	if spec.extra_q:
		clauses.append(f"({spec.extra_q})")
	return _call(_client().matches, resource or spec.entity, query=" and ".join(clauses))


def _one_row(rows: list, what: str, hint: str = "") -> dict | None:
	if len(rows) > 1:
		message = _("More than one Fusion {0} matches").format(what)
		if hint:
			message += _("; {0}").format(hint)
		frappe.throw(message)
	return rows[0] if rows else None


@frappe.whitelist()
def get_item(item_number: str, organization_code: str | None = None) -> dict | None:
	"""One item by its Item Number on the mapped Item resource (itemsV2 by default).
	Fusion keeps an item row per inventory organization, so pass `organization_code`
	when the number alone matches several."""
	spec = _spec("Item")
	rows = _keyed_rows(spec, {"ItemNumber": item_number, "OrganizationCode": organization_code})
	return _one_row(rows, "item with that Item Number", "pass organization_code")


@frappe.whitelist()
def list_items(query: str | None = None, fields: str | None = None, limit: int | None = 100) -> list:
	"""Items matching an optional `q` finder on the mapped Item resource, for example
	`OrganizationCode="M1" and ItemNumber="MTS-100"`."""
	return _call(
		_client().collection,
		_spec("Item").entity,
		query=_query(query, _spec("Item")),
		fields=[name.strip() for name in (fields or "").split(",") if name.strip()] or None,
		limit=_limit(limit),
	)


@frappe.whitelist()
def get_work_order(work_order_number: str, organization_code: str | None = None) -> dict | None:
	"""One discrete manufacturing work order by its Work Order Number on the mapped
	Work Order resource. Pass `organization_code` when the number is not unique."""
	spec = _spec("Work Order")
	rows = _keyed_rows(spec, {"WorkOrderNumber": work_order_number, "OrganizationCode": organization_code})
	return _one_row(rows, "work order with that number", "pass organization_code")


@frappe.whitelist()
def list_work_orders(query: str | None = None, fields: str | None = None, limit: int | None = 50) -> list:
	"""Discrete work orders matching an optional `q` finder, for example
	`WorkOrderStatusCode="Released"`."""
	return _call(
		_client().collection,
		_spec("Work Order").entity,
		query=_query(query, _spec("Work Order")),
		fields=[name.strip() for name in (fields or "").split(",") if name.strip()] or None,
		limit=_limit(limit),
	)


def _operation_path(work_order_number: str, organization_code: str | None) -> str | None:
	"""The child-collection path for one work order's operations
	(`workOrders/{WorkOrderId}/child/WorkOrderOperation` by default), or None when the
	work order does not exist. The parent lookup follows the Job Card spec's parent
	key fields; arguments the spec does not name are simply not filtered on."""
	spec = _spec("Job Card")
	values = {"OrganizationCode": organization_code, "WorkOrderNumber": work_order_number}
	clauses = [
		q_clause(name, values[name]) for name in spec.parent_key_fields if (values.get(name) or "").strip()
	]
	if not clauses:
		frappe.throw(_("The Job Card mapping's parent key fields are not covered by these arguments"))
	orders = _call(_client().matches, spec.parent_entity, query=" and ".join(clauses))
	if len(orders) > 1:
		frappe.throw(_("More than one Fusion work order has number {0}").format(work_order_number))
	if not orders:
		return None
	parent_id = orders[0].get(spec.parent_id_field)
	if parent_id in (None, ""):
		frappe.throw(_("The Fusion work order carries no {0}").format(spec.parent_id_field))
	return spec.child_path(parent_id)


@frappe.whitelist()
def list_work_order_operations(
	work_order_number: str, organization_code: str | None = None, limit: int | None = 100
) -> list:
	"""The operations of one discrete work order (its Job Cards in FoaMES terms),
	read through the work order's child collection."""
	path = _operation_path(work_order_number, organization_code)
	if path is None:
		return []
	return _call(_client().collection, path, query=_query(None, _spec("Job Card")), limit=_limit(limit))


@frappe.whitelist()
def get_work_order_operation(
	work_order_number: str,
	operation_sequence_number: str,
	organization_code: str | None = None,
) -> dict | None:
	"""One work order operation by work order number and operation sequence number."""
	path = _operation_path(work_order_number, organization_code)
	if path is None:
		return None
	spec = _spec("Job Card")
	rows = _keyed_rows(
		spec,
		{"OperationSequenceNumber": operation_sequence_number},
		resource=path,
	)
	return _one_row(rows, "operation on that work order", "check the operation sequence number")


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
					"organization_code": s(
						"Inventory Organization Code, when the work order number is not unique"
					),
				},
				["work_order_number", "operation_sequence_number"],
			),
		),
	]
