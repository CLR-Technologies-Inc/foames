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

"""Which Acumatica contract entities each kernel reference type resolves to.

Acumatica's contract-based REST API exposes each endpoint's entities under
`{instance}/entity/{Endpoint}/{Version}/{Entity}`; an External Reference's `external_id`
is the entity's key value(s), `|`-separated when a record has more than one key field —
for example a Job Card is `PRODUCTION_ORDER|OPERATION_NBR` on the
`ProductionOrderDetail` entity's `Operations` expansion.

The defaults map only where the correspondence is defensible from Acumatica's published
contract documentation: an Item is a Stock Item on the Default endpoint, a Location is a
Warehouse, a Workstation is a Work Center, a Work Order is a Production Order, and a Job
Card is one operation of a production order. Field names were taken from Acumatica's
public examples and release notes; a site verifies them against the endpoint's
`swagger.json` (Web Service Endpoints, SM207060) and overrides anything that differs in
Acumatica Settings. Everything else — Bill of Materials, Routing, Operation, Batch,
Serial Number, Stock Movement, Unit of Measure, Asset — is left for the site to map.
"""

from __future__ import annotations

from dataclasses import dataclass

from foames.foames_adapters.acumatica.rest import odata_quote, unwrap

KEY_SEPARATOR = "|"


@dataclass(frozen=True)
class EntitySpec:
	"""What one kernel reference type resolves to on an Acumatica contract endpoint."""

	entity: str  # contract entity name, for example StockItem or ProductionOrderDetail
	endpoint: str = ""  # contract endpoint; empty uses the endpoint in Acumatica Settings
	version: str = ""  # contract version; empty uses the version in Acumatica Settings
	key_fields: tuple[str, ...] = ()  # fields that identify the record, in external_id order
	label_fields: tuple[str, ...] = ()  # fields tried for the display label, in order
	expand: str = ""  # $expand value for the lookup, for example Operations
	child_expand: str = ""  # expanded child array a composite id picks from, for example Operations
	child_key: str = ""  # field inside child_expand that the last id part matches
	extra_filter: str = ""  # ANDed into every lookup, for example a status restriction

	def accepts_id_parts(self, parts: list[str]) -> bool:
		"""Whether an external_id split on `|` has the right number of parts."""
		return len(parts) == len(self.key_fields) + (1 if self.child_key else 0)

	def filter_for(self, key_values: tuple[str, ...]) -> str:
		"""The OData `$filter` for the record's key fields, plus any site restriction."""
		clauses = [
			f"{name} eq {odata_quote(value)}" for name, value in zip(self.key_fields, key_values, strict=True)
		]
		if self.extra_filter:
			clauses.append(f"({self.extra_filter})")
		return " and ".join(clauses)


DEFAULT_ENTITIES: dict[str, EntitySpec] = {
	"Item": EntitySpec(
		entity="StockItem",
		key_fields=("InventoryID",),
		label_fields=("InventoryCD", "Description"),
	),
	"Location": EntitySpec(
		entity="Warehouse",
		key_fields=("WarehouseID",),
		label_fields=("Description", "WarehouseID"),
	),
	"Workstation": EntitySpec(
		entity="WorkCenter",
		endpoint="Manufacturing",
		key_fields=("WorkCenterID",),
		label_fields=("Description", "WorkCenterID"),
	),
	"Work Order": EntitySpec(
		entity="ProductionOrder",
		endpoint="Manufacturing",
		key_fields=("ProductionNbr",),
		label_fields=("ProductionNbr", "InventoryID"),
		expand="OrderOperations",
	),
	# A Job Card is one operation of a production order: `ORDER|OPERATION_NBR`. The detail
	# entity carries the order's operations as the `Operations` expansion.
	"Job Card": EntitySpec(
		entity="ProductionOrderDetail",
		endpoint="Manufacturing",
		key_fields=("ProductionNbr",),
		label_fields=("ProductionNbr",),
		expand="Operations",
		child_expand="Operations",
		child_key="OperationNbr",
	),
}


def spec_from_override(row: dict) -> EntitySpec:
	"""Build a spec from an Acumatica Entity Mapping row: `key_fields` and `label_fields` are
	comma-separated field names; empty strings mean "use the settings default" for endpoint
	and version."""
	key_fields = _fields(row.get("key_fields"))
	if not key_fields:
		raise ValueError("Key Fields is required: the Acumatica fields that identify the record")
	if not (row.get("entity") or "").strip():
		raise ValueError("Entity is required: the contract entity name, for example StockItem")
	child_key = (row.get("child_key") or "").strip()
	return EntitySpec(
		entity=(row.get("entity") or "").strip(),
		endpoint=(row.get("endpoint") or "").strip(),
		version=(row.get("version") or "").strip(),
		key_fields=key_fields,
		label_fields=_fields(row.get("label_fields")),
		expand=(row.get("expand") or "").strip(),
		child_expand=(row.get("child_expand") or "").strip(),
		child_key=child_key,
		extra_filter=(row.get("extra_filter") or "").strip(),
	)


def _fields(value) -> tuple[str, ...]:
	return tuple(part.strip() for part in str(value or "").split(",") if part.strip())


def split_external_id(external_id: str) -> list[str]:
	"""An External Reference's id as parts: `A|B` -> `["A", "B"]`; whitespace is trimmed."""
	return [part.strip() for part in str(external_id or "").split(KEY_SEPARATOR)]


def parse_external_id(spec: EntitySpec, external_id: str) -> tuple[tuple[str, ...], str]:
	"""`(key values, child value)` out of an external_id for this spec. Raises ValueError when
	the id does not have the parts the spec expects."""
	parts = split_external_id(external_id)
	if not spec.accepts_id_parts(parts) or not all(parts):
		wanted = len(spec.key_fields) + (1 if spec.child_key else 0)
		shape = KEY_SEPARATOR.join(["KEY"] * len(spec.key_fields) + (["CHILD"] if spec.child_key else []))
		raise ValueError(f"{external_id!r} is not a {wanted}-part id for this mapping; write it as {shape}")
	if spec.child_key:
		return tuple(parts[:-1]), parts[-1]
	return tuple(parts), ""


def record_label(record: dict, spec: EntitySpec, fallback: str = "") -> str:
	"""The text shown for a resolved record: the first configured label field that has a
	value, then the key fields, then the caller's fallback."""
	if isinstance(record, dict):
		for name in spec.label_fields:
			value = record.get(name)
			if value not in (None, ""):
				return str(unwrap(value))
		keys = [
			str(unwrap(record.get(name))) for name in spec.key_fields if record.get(name) not in (None, "")
		]
		if keys:
			return KEY_SEPARATOR.join(keys)
	return fallback


def pick_child(record: dict, spec: EntitySpec, child_value: str) -> dict | None:
	"""The expanded child row whose `child_key` equals `child_value` (compared as text)."""
	if not spec.child_expand or not isinstance(record, dict):
		return None
	children = record.get(spec.child_expand)
	if not isinstance(children, list):
		return None
	for child in children:
		if isinstance(child, dict) and str(unwrap(child.get(spec.child_key))) == str(child_value):
			return child
	return None
