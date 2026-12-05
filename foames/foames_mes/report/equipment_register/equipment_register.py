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

"""One register of the site's equipment: machines, facility assets, P&ID equipment, measuring
instruments and the physical assets of the topology graph (hosts, network devices, racks), with make,
model, serial, firmware, calibration status and, for machines, where their qualification stands. Rows
missing their make, model or serial number say so, so the register can be completed before IQ."""

import frappe
from frappe import _

from foames.foames_mes import calibration as cal


def _rows(doctype, fields, filters=None):
	if not frappe.db.table_exists(doctype) or not frappe.has_permission(doctype, "read"):
		return []
	return frappe.get_list(doctype, fields=fields, filters=filters or {}, limit_page_length=0)


def _qualification_by_machine() -> dict:
	try:
		from foames.foames_validation.api import qualification_rows
	except ImportError:
		return {}
	if not frappe.has_permission("Validation Execution", "read"):
		return {}
	out = {}  # skipcq: TYP-068
	for row in qualification_rows(for_user=True):
		if row["subject_type"] == "Machine":
			out.setdefault(row["subject"], []).append(f"{row['protocol_type']} {row['status']}")
	return {k: ", ".join(v) for k, v in out.items()}


def collect(kinds=None) -> list[dict]:
	kinds = set(kinds or cal.REGISTER_KINDS)
	rows = []
	if "Machine" in kinds:
		qualification = _qualification_by_machine()
		for m in _rows(
			"Machine",
			[
				"name",
				"title",
				"line",
				"status",
				"manufacturer",
				"model_number",
				"serial_number",
				"firmware_version",
				"installed_on",
			],
		):
			row = cal.register_row(
				"Machine", {**m, "doctype": "Machine", "location": m.line, "identifier": m.name}
			)
			row["qualification"] = qualification.get(m.name, "")
			rows.append(row)
	if "Facility Asset" in kinds:
		for a in _rows(
			"Facility Asset",
			["name", "title", "system", "zone", "status", "manufacturer", "model_number", "serial_number"],
		):
			rows.append(
				cal.register_row(
					"Facility Asset",
					{**a, "doctype": "Facility Asset", "location": a.zone, "title": a.title or a.system},
				)
			)
	if "P&ID Equipment" in kinds:
		for c in _rows(
			"PID Component",
			["name", "description", "component_class", "plant_area", "machine"],
			{"component_type": "Equipment", "disabled": 0},
		):
			rows.append(
				cal.register_row(
					"P&ID Equipment",
					{
						**c,
						"doctype": "PID Component",
						"title": c.description or c.component_class,
						"location": c.plant_area or c.machine,
					},
				)
			)
	if "Measuring Instrument" in kinds:
		for i in _rows(
			"Measuring Instrument",
			[
				"name",
				"title",
				"machine",
				"location",
				"status",
				"manufacturer",
				"model_number",
				"serial_number",
				"next_due_on",
			],
		):
			rows.append(
				cal.register_row(
					"Measuring Instrument",
					{
						**i,
						"doctype": "Measuring Instrument",
						"location": i.location or i.machine,
						"calibration_status": i.status,
						"status": "",
					},
				)
			)
	if "Topology Asset" in kinds:
		for t in _rows(
			"Topology Asset",
			["name", "title", "kind", "status"],
			{"layer": "Physical", "kind": ("in", ("Host", "Network Device", "Equipment")), "disabled": 0},
		):
			rows.append(
				cal.register_row(
					"Topology Asset", {**t, "doctype": "Topology Asset", "title": t.title or t.kind}
				)
			)
	return rows


def execute(filters=None):
	filters = frappe._dict(
		filters or {}
	)  # skipcq: PYL-W0212 -- frappe._dict is Frappe's attribute-access dict; the underscore is historical
	rows = collect([filters.kind] if filters.get("kind") else None)
	for row in rows:
		row["missing"] = ", ".join(row["missing"])
	if filters.get("incomplete_only"):
		rows = [r for r in rows if r["missing"]]
	return columns(), rows


def columns():
	return [
		{"fieldname": "kind", "label": _("Kind"), "fieldtype": "Data", "width": 150},
		{"fieldname": "doctype", "label": _("Record Type"), "fieldtype": "Data", "hidden": 1},
		{
			"fieldname": "name",
			"label": _("Record"),
			"fieldtype": "Dynamic Link",
			"options": "doctype",
			"width": 150,
		},
		{"fieldname": "title", "label": _("Description"), "fieldtype": "Data", "width": 200},
		{"fieldname": "location", "label": _("Location"), "fieldtype": "Data", "width": 130},
		{"fieldname": "manufacturer", "label": _("Manufacturer"), "fieldtype": "Data", "width": 130},
		{"fieldname": "model_number", "label": _("Model"), "fieldtype": "Data", "width": 120},
		{"fieldname": "serial_number", "label": _("Serial"), "fieldtype": "Data", "width": 120},
		{"fieldname": "firmware_version", "label": _("Firmware"), "fieldtype": "Data", "width": 100},
		{"fieldname": "installed_on", "label": _("Installed"), "fieldtype": "Date", "width": 100},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 100},
		{"fieldname": "calibration_status", "label": _("Calibration"), "fieldtype": "Data", "width": 120},
		{"fieldname": "next_due_on", "label": _("Calibration Due"), "fieldtype": "Date", "width": 110},
		{"fieldname": "qualification", "label": _("Qualification"), "fieldtype": "Data", "width": 200},
		{"fieldname": "missing", "label": _("Missing"), "fieldtype": "Data", "width": 180},
	]
