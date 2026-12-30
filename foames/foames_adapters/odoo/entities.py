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

"""Which Odoo models each kernel reference type resolves to.

Odoo's External JSON-2 API addresses records by model and method
(`/json/2/{model}/search_read`), so an External Reference's `external_id` is the value of
one lookup field on the mapped model — `default_code` for an Item, `complete_name` for a
Location, `name` for a work center or production order, the database `id` for a work order. The mapping row can
change the model, the lookup field, the label fields and an extra domain.

The defaults map only where the correspondence is defensible from Odoo's documented
models: an Item is a `product.product`, a Location is an internal `stock.location`, a
Workstation is an `mrp.workcenter`, a Work Order is an `mrp.production` and a Job Card is
an `mrp.workorder`. Bill of Materials, Routing, Operation, Batch, Serial Number, Stock
Movement, Unit of Measure and Asset have no default; a site maps them deliberately once
it knows its own model and field names (every database's `/doc` page lists them).
"""

from __future__ import annotations

import json
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelSpec:
	"""What one kernel reference type resolves to on an Odoo database."""

	model: str  # Odoo model, for example product.product or mrp.production
	lookup_field: str = "id"  # field the External Reference's external_id matches
	label_fields: tuple[str, ...] = ("display_name",)  # fields tried for the label, in order
	domain: tuple = ()  # extra domain clauses ANDed into every lookup

	def lookup_domain(self, external_id: str) -> list:
		"""The Odoo domain that finds the record: the lookup field equals the id, plus the
		spec's own restrictions. `id` lookups compare as integers."""
		as_id = self.lookup_field == "id" and str(external_id).strip().isdigit()
		value: str | int = int(external_id) if as_id else external_id
		clauses = [[self.lookup_field, "=", value]]
		clauses.extend([list(clause) for clause in self.domain])
		return clauses


DEFAULT_MODELS: dict[str, ModelSpec] = {
	"Item": ModelSpec(model="product.product", lookup_field="default_code"),
	"Location": ModelSpec(
		model="stock.location",
		lookup_field="complete_name",
		domain=(("usage", "=", "internal"),),
	),
	"Workstation": ModelSpec(model="mrp.workcenter", lookup_field="name"),
	"Work Order": ModelSpec(model="mrp.production", lookup_field="name"),
	# A work order's `name` is its operation name, repeated across manufacturing orders, so a
	# Job Card is looked up by its database id.
	"Job Card": ModelSpec(model="mrp.workorder", lookup_field="id"),
}


def spec_from_override(row: dict) -> ModelSpec:
	"""Build a spec from an Odoo Model Mapping row: `label_fields` is comma-separated and
	`domain` is a JSON list of Odoo domain clauses, for example `[[\"usage\",\"=\",\"internal\"]]`."""
	model = (row.get("model") or "").strip()
	if not model:
		raise ValueError("Model is required: the Odoo model name, for example product.product")
	lookup_field = (row.get("lookup_field") or "id").strip() or "id"
	label_fields = tuple(
		part.strip() for part in str(row.get("label_fields") or "").split(",") if part.strip()
	)
	domain = _parse_domain(row.get("domain"))
	return ModelSpec(
		model=model,
		lookup_field=lookup_field,
		label_fields=label_fields or ("display_name",),
		domain=tuple(tuple(clause) for clause in domain),
	)


def _parse_domain(value) -> list:
	"""The mapping row's domain as a list of clauses; empty means no restriction."""
	text = str(value or "").strip()
	if not text:
		return []
	try:
		domain = json.loads(text)
	except ValueError as e:
		raise ValueError(f"Domain is not valid JSON: {e}")
	if not isinstance(domain, list):
		raise ValueError('Domain must be a JSON list of clauses, for example [["usage","=","internal"]]')
	for clause in domain:
		if not (isinstance(clause, (list, tuple)) and len(clause) == 3):
			raise ValueError("Each domain clause must be [field, operator, value]")
	return domain


def label_value(value):
	"""The display text of a field value: many2one and many2many fields answer `[id, name]`
	or `[[id, name], ...]`; take the name. Everything else is shown as itself."""
	if isinstance(value, (list, tuple)):
		if len(value) == 2 and isinstance(value[1], str):
			return value[1]
		if value and isinstance(value[0], (list, tuple)) and len(value[0]) == 2:
			return ", ".join(str(item[1]) for item in value if isinstance(item, (list, tuple)))
		return ", ".join(str(item) for item in value)
	return value


def record_label(record: dict, spec: ModelSpec, fallback: str = "") -> str:
	"""The text shown for a resolved record: the first configured label field that has a
	value, then the lookup field, then the caller's fallback."""
	if isinstance(record, dict):
		for name in spec.label_fields:
			value = record.get(name)
			if value not in (None, "", [], False):
				text = label_value(value)
				if text not in (None, ""):
					return str(text)
		value = record.get(spec.lookup_field)
		if value not in (None, ""):
			return str(label_value(value))
	return fallback
