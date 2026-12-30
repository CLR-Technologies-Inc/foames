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

"""ERPNext adapter.

ERPNext is optional. Nothing here is imported from ERPNext and no FoaMES DocType links to an
ERPNext DocType, so FoaMES installs and runs on a plain Frappe site. When ERPNext is installed on
the same site, references are resolved straight from its tables, postings go through the ERPNext
Outbox, and ERPNext document events keep External References current.

The package is laid out as:

- `details.py`: what is read for each reference type (Work Order operations, BOM items ...).
- `postings.py`: the outbox rules (operations, idempotency marker, error classes, retry), Frappe-free.
- `executor.py`: performs a posting against ERPNext's own whitelisted functions.
- `sync.py`: ERPNext document events that refresh External References.
- `floor.py`: Job Cards and Work Orders in the floor snapshot, and a rule built on them.
- `api.py`: the whitelisted endpoints agents and integrations call.
"""

import frappe

from foames.foames_adapters.base import ERPAdapter, ResolvedReference

ADAPTER_KEY = "ERPNext"

# ERPNext DocType per kernel reference type, and the field used as a human-readable label.
ERPNEXT_DOCTYPES = {
	"Item": ("Item", "item_name"),
	"Unit of Measure": ("UOM", "uom_name"),
	"Batch": ("Batch", "batch_id"),
	"Serial Number": ("Serial No", "serial_no"),
	"Work Order": ("Work Order", "production_item"),
	"Operation": ("Operation", "description"),
	"Location": ("Warehouse", "warehouse_name"),
	"Stock Movement": ("Stock Entry", "stock_entry_type"),
	"Job Card": ("Job Card", "operation"),
	"Bill of Materials": ("BOM", "item"),
	"Routing": ("Routing", "routing_name"),
	"Workstation": ("Workstation", "workstation_name"),
	"Asset": ("Asset", "asset_name"),
}

# The reverse map, for document events coming from ERPNext.
REFERENCE_TYPES_BY_DOCTYPE = {
	doctype: reference_type for reference_type, (doctype, _) in ERPNEXT_DOCTYPES.items()
}


def erpnext_installed() -> bool:
	return "erpnext" in frappe.get_installed_apps()


class ERPNextAdapter(ERPAdapter):
	key = ADAPTER_KEY
	label = "ERPNext"
	reference_map = {reference_type: doctype for reference_type, (doctype, _) in ERPNEXT_DOCTYPES.items()}  # noqa: RUF012

	@staticmethod
	def is_available() -> bool:
		return erpnext_installed()

	@staticmethod
	def fetch(erp_type: str, reference_type: str, external_id: str) -> ResolvedReference | None:
		from foames.foames_adapters.erpnext.details import get_details

		label_field = ERPNEXT_DOCTYPES[reference_type][1]
		data = get_details(erp_type, reference_type, external_id, extra_fields=(label_field,))
		if data is None:
			return None
		return ResolvedReference(
			reference_type=reference_type,
			external_id=data["name"],
			label=data.get(label_field) or data["name"],
			data=data,
		)
