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

"""Which Fusion SCM REST resources each kernel reference type resolves to.

A Fusion resource is addressed as `/fscmRestApi/resources/{version}/{resource}`; an
External Reference's `external_id` is the resource's key value(s), `|`-separated —
`ORGANIZATION_CODE|ITEM_NUMBER` for an Item, and for a child record the parent's key
values come first, as in a Job Card's
`ORGANIZATION_CODE|WORK_ORDER_NUMBER|OPERATION_SEQUENCE_NUMBER`.

The defaults map only where the correspondence is defensible from Fusion's published
REST surface and Oracle's own integration samples: an Item is an `itemsV2` row keyed
by `OrganizationCode` and `ItemNumber` (Fusion keeps one item row per inventory
organization, so the number alone is not unique), a Work Order is a discrete
`workOrders` row keyed by `OrganizationCode` and `WorkOrderNumber`, and a Job Card is
one operation of a work order — Fusion exposes operations only as the child
collection `workOrders/{WorkOrderId}/child/WorkOrderOperation`, so the spec resolves
the parent work order first and its id is `ORGANIZATION_CODE|WORK_ORDER_NUMBER|
OPERATION_SEQUENCE_NUMBER`. Field names follow Oracle's public REST reference and
the shapes in Oracle's own UPL-licensed `fusion-scm-nodes` samples; a site verifies
them against its pod's resource metadata and overrides anything that differs in
Oracle Fusion Settings. Everything else — Bill of Materials, Routing, Operation,
Batch, Serial Number, Stock Movement, Unit of Measure, Location, Workstation, Asset —
is left for the site to map.
"""

from __future__ import annotations

from dataclasses import dataclass

from foames.foames_adapters.oracle_fusion.rest import q_clause

KEY_SEPARATOR = "|"


@dataclass(frozen=True)
class EntitySpec:
	"""What one kernel reference type resolves to on a Fusion SCM resource.

	A spec with `parent_entity` set resolves a child collection: the leading
	`parent_key_fields` parts of the external id find the parent record, its
	`parent_id_field` value goes into the child path, and the remaining parts key
	the child row.
	"""

	entity: (
		str  # resource name, for example workOrders or itemsV2; for a child spec, the child collection name
	)
	key_fields: tuple[str, ...] = ()  # fields that identify the record, in external_id order
	label_fields: tuple[str, ...] = ()  # fields tried for the display label, in order
	extra_q: str = ""  # extra q expression ANDed into every lookup, for example a status restriction
	parent_entity: str = ""  # for a child spec: the parent's resource, for example workOrders
	parent_key_fields: tuple[str, ...] = ()  # the parent's key fields, the leading external_id parts
	parent_id_field: str = ""  # the parent row field that carries its resource id, for example WorkOrderId

	@property
	def id_part_count(self) -> int:
		return len(self.key_fields) + len(self.parent_key_fields)

	def accepts_id_parts(self, parts: list[str]) -> bool:
		"""Whether an external_id split on `|` has the right number of parts."""
		return len(parts) == self.id_part_count

	def query_for(self, key_values: tuple[str, ...]) -> str:
		"""The `q` finder expression for the record's own key fields on its own resource,
		plus any site restriction. Pass only this spec's own key values — for a child
		spec that is the parts after the parent's."""
		clauses = [q_clause(name, value) for name, value in zip(self.key_fields, key_values, strict=True)]
		if self.extra_q:
			clauses.append(f"({self.extra_q})")
		return " and ".join(clauses)

	def parent_query_for(self, parent_values: tuple[str, ...]) -> str:
		"""The `q` finder that finds the parent record of a child spec."""
		return " and ".join(
			q_clause(name, value) for name, value in zip(self.parent_key_fields, parent_values, strict=True)
		)

	def child_path(self, parent_id) -> str:
		"""The resource path of this spec's child collection under one parent record."""
		return f"{self.parent_entity}/{parent_id}/child/{self.entity}"


DEFAULT_ENTITIES: dict[str, EntitySpec] = {
	"Item": EntitySpec(
		entity="itemsV2",
		key_fields=("OrganizationCode", "ItemNumber"),
		label_fields=("ItemDescription", "ItemNumber"),
	),
	"Work Order": EntitySpec(
		entity="workOrders",
		key_fields=("OrganizationCode", "WorkOrderNumber"),
		label_fields=("Description", "WorkOrderNumber", "WorkOrderStatusCode"),
	),
	# A Job Card is one operation of a discrete work order. Fusion exposes work order
	# operations only as a child collection —
	# `workOrders/{WorkOrderId}/child/WorkOrderOperation` — so the leading id parts
	# find the parent work order and the last part keys the operation:
	# `ORGANIZATION_CODE|WORK_ORDER_NUMBER|OPERATION_SEQUENCE_NUMBER`.
	"Job Card": EntitySpec(
		entity="WorkOrderOperation",
		key_fields=("OperationSequenceNumber",),
		label_fields=("OperationName", "OperationDescription", "OperationSequenceNumber"),
		parent_entity="workOrders",
		parent_key_fields=("OrganizationCode", "WorkOrderNumber"),
		parent_id_field="WorkOrderId",
	),
}


def spec_from_override(row: dict) -> EntitySpec:
	"""Build a spec from an Oracle Fusion Entity Mapping row: `key_fields` and
	`label_fields` are comma-separated field names. `parent_entity`,
	`parent_key_fields` and `parent_id_field` turn the spec into a child-collection
	lookup (for example work order operations under a work order)."""
	key_fields = _fields(row.get("key_fields"))
	if not key_fields:
		raise ValueError("Key Fields is required: the Fusion fields that identify the record")
	if not (row.get("entity") or "").strip():
		raise ValueError("Entity is required: the Fusion resource name, for example workOrders")
	parent_entity = (row.get("parent_entity") or "").strip()
	parent_key_fields = _fields(row.get("parent_key_fields"))
	parent_id_field = (row.get("parent_id_field") or "").strip()
	if parent_entity and not (parent_key_fields and parent_id_field):
		raise ValueError("A Parent Entity needs Parent Key Fields and a Parent Id Field")
	if not parent_entity and (parent_key_fields or parent_id_field):
		raise ValueError("Parent Key Fields and Parent Id Field need a Parent Entity")
	return EntitySpec(
		entity=(row.get("entity") or "").strip(),
		key_fields=key_fields,
		label_fields=_fields(row.get("label_fields")),
		extra_q=(row.get("extra_q") or "").strip(),
		parent_entity=parent_entity,
		parent_key_fields=parent_key_fields,
		parent_id_field=parent_id_field,
	)


def _fields(value) -> tuple[str, ...]:
	return tuple(part.strip() for part in str(value or "").split(",") if part.strip())


def split_external_id(external_id: str) -> list[str]:
	"""An External Reference's id as parts: `A|B` -> `["A", "B"]`; whitespace is trimmed."""
	return [part.strip() for part in str(external_id or "").split(KEY_SEPARATOR)]


def parse_external_id(spec: EntitySpec, external_id: str) -> tuple[str, ...]:
	"""The key values out of an external_id for this spec. Raises ValueError when the id
	does not have the parts the spec expects."""
	parts = split_external_id(external_id)
	if not spec.accepts_id_parts(parts) or not all(parts):
		wanted = spec.id_part_count
		shape = KEY_SEPARATOR.join(["KEY"] * wanted)
		raise ValueError(f"{external_id!r} is not a {wanted}-part id for this mapping; write it as {shape}")
	return tuple(parts)


def record_label(record: dict, spec: EntitySpec, fallback: str = "") -> str:
	"""The text shown for a resolved record: the first configured label field that has a
	value, then the key fields, then the caller's fallback."""
	if isinstance(record, dict):
		for name in spec.label_fields:
			value = record.get(name)
			if value not in (None, ""):
				return str(value)
		keys = [str(record.get(name)) for name in spec.key_fields if record.get(name) not in (None, "")]
		if keys:
			return KEY_SEPARATOR.join(keys)
	return fallback
