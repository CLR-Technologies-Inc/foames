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
External Reference's `external_id` is the resource's key value(s), `|`-separated when a
record has more than one key field — for example a Job Card is
`WORK_ORDER_NUMBER|OPERATION_SEQUENCE_NUMBER` on `workOrderOperations`.

The defaults map only where the correspondence is defensible from Fusion's published
REST surface: an Item is an `inventoryItems` row keyed by `OrganizationCode` and
`ItemNumber` (Fusion keeps one item row per inventory organization, so the number
alone is not unique), a Work Order is a discrete `workOrders` row keyed by
`WorkOrderNumber`, and a Job Card is one operation of a work order on
`workOrderOperations`. Field names follow Oracle's public REST reference, the shapes
in Oracle's own UPL-licensed `fusion-scm-nodes` samples and public Fusion clients;
a site verifies them against its pod's resource metadata and overrides anything that
differs in Oracle Fusion Settings. Everything else — Bill of Materials, Routing,
Operation, Batch, Serial Number, Stock Movement, Unit of Measure, Location,
Workstation, Asset — is left for the site to map.
"""

from __future__ import annotations

from dataclasses import dataclass

from foames.foames_adapters.oracle_fusion.rest import q_clause

KEY_SEPARATOR = "|"


@dataclass(frozen=True)
class EntitySpec:
	"""What one kernel reference type resolves to on a Fusion SCM resource."""

	entity: str  # resource name, for example workOrders or inventoryItems
	key_fields: tuple[str, ...] = ()  # fields that identify the record, in external_id order
	label_fields: tuple[str, ...] = ()  # fields tried for the display label, in order
	extra_q: str = ""  # extra q expression ANDed into every lookup, for example a status restriction

	def accepts_id_parts(self, parts: list[str]) -> bool:
		"""Whether an external_id split on `|` has the right number of parts."""
		return len(parts) == len(self.key_fields)

	def query_for(self, key_values: tuple[str, ...]) -> str:
		"""The `q` finder expression for the record's key fields, plus any site restriction."""
		clauses = [q_clause(name, value) for name, value in zip(self.key_fields, key_values, strict=True)]
		if self.extra_q:
			clauses.append(f"({self.extra_q})")
		return " and ".join(clauses)


DEFAULT_ENTITIES: dict[str, EntitySpec] = {
	"Item": EntitySpec(
		entity="inventoryItems",
		key_fields=("OrganizationCode", "ItemNumber"),
		label_fields=("Description", "ItemNumber"),
	),
	"Work Order": EntitySpec(
		entity="workOrders",
		key_fields=("WorkOrderNumber",),
		label_fields=("Description", "WorkOrderNumber", "WorkOrderStatusCode"),
	),
	# A Job Card is one operation of a discrete work order:
	# `WORK_ORDER_NUMBER|OPERATION_SEQUENCE_NUMBER` on workOrderOperations.
	"Job Card": EntitySpec(
		entity="workOrderOperations",
		key_fields=("WorkOrderNumber", "OperationSequenceNumber"),
		label_fields=("Description", "WorkOrderNumber", "OperationSequenceNumber"),
	),
}


def spec_from_override(row: dict) -> EntitySpec:
	"""Build a spec from an Oracle Fusion Entity Mapping row: `key_fields` and
	`label_fields` are comma-separated field names."""
	key_fields = _fields(row.get("key_fields"))
	if not key_fields:
		raise ValueError("Key Fields is required: the Fusion fields that identify the record")
	if not (row.get("entity") or "").strip():
		raise ValueError("Entity is required: the Fusion resource name, for example workOrders")
	return EntitySpec(
		entity=(row.get("entity") or "").strip(),
		key_fields=key_fields,
		label_fields=_fields(row.get("label_fields")),
		extra_q=(row.get("extra_q") or "").strip(),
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
		wanted = len(spec.key_fields)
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
