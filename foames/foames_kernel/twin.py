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

"""ISO 23247 observable manufacturing element (OME) descriptors and the twin conformance check.

Reads only. Each Machine, Signal Binding and Facility Asset a user may read is described as an OME
(see ome.py for the rules); the check lists the ones without a device communication path, without
data on it, with stale data, or without a link to another system where the record has one.

	get_ome_descriptors     the descriptors, optionally for one DocType
	check_twin_conformance  findings and a summary

Both need only read access to the records they describe.
"""

import frappe
from frappe import _
from frappe.utils import now_datetime

from foames.foames_kernel import ome

DOCTYPES = ("Machine", "Signal Binding", "Facility Asset")
OME_FIELDS = ["ome_type", "ome_identifier", "ome_sync_source", "twin_level"]
DEFAULT_STALE_SECONDS = 15 * 60
DESCRIPTORS_TOOL = (
	"What each Machine, Signal Binding and Facility Asset represents as an ISO 23247 observable "
	"manufacturing element: OME type, identifier, sync source, last sync time and twin level "
	"(Digital Model, Digital Shadow or Digital Twin)."
)
CONFORMANCE_TOOL = (
	"Lists the observable manufacturing elements that lack a device communication path, have "
	"received no data, hold stale data, or lack a link to an ERP or other system record, each with "
	"the ISO 23247 clause it relates to, and a summary by OME type and twin level."
)


def _common(row, doctype: str, default_type: str) -> dict:
	return {
		"doctype": doctype,
		"name": row.name,
		"ome_type": row.ome_type,
		"identifier": row.ome_identifier,
		"declared_level": row.twin_level,
		"default_type": default_type,
	}


def _last_seen(names: list[str]) -> dict:
	"""``last_seen`` for the named machines. Read through the query builder: Frappe v15's
	``get_list`` drops any requested field whose name contains an optional column name such as
	``_seen`` when the table lacks that column, and Machine does not track ``_seen``."""
	if not names:
		return {}
	machine = frappe.qb.DocType("Machine")
	rows = (
		frappe.qb.from_(machine)
		.select(machine.name, machine.last_seen)
		.where(machine.name.isin(names))
		.run(as_dict=True)
	)
	return {r.name: r.last_seen for r in rows}


def _machines() -> list[dict]:
	if not frappe.has_permission("Machine", "read"):
		return []
	minutes = frappe.db.get_single_value("Machine Data Settings", "stale_after_minutes") or 15
	rows = frappe.get_list(
		"Machine",
		filters={"disabled": 0},
		fields=[
			"name",
			"title",
			"source_id",
			"workstation_reference",
			"location_reference",
			"asset_reference",
			"current_job_reference",
			*OME_FIELDS,
		],
		limit_page_length=0,
	)
	seen = _last_seen([row.name for row in rows])
	return [
		ome.descriptor(
			**_common(row, "Machine", "Equipment"),
			title=row.title,
			sync_source=row.ome_sync_source
			or (f"machine events ({row.source_id})" if row.source_id else None),
			last_synced_at=seen.get(row.name),
			cross_system_links=[
				row.workstation_reference,
				row.location_reference,
				row.asset_reference,
				row.current_job_reference,
			],
			stale_after_seconds=int(minutes) * 60,
		)
		for row in rows
	]


def _signal_bindings() -> list[dict]:
	if not frappe.has_permission("Signal Binding", "read"):
		return []
	rows = frappe.get_list(
		"Signal Binding",
		filters={"disabled": 0},
		fields=[
			"name",
			"signal",
			"physical_asset",
			"provider",
			"last_value_at",
			"stale_after_seconds",
			*OME_FIELDS,
		],
		limit_page_length=0,
	)
	default = int(frappe.db.get_single_value("Topology Settings", "stale_after_seconds") or 900)
	return [
		ome.descriptor(
			**_common(row, "Signal Binding", "Equipment"),
			title=f"{row.signal} at {row.physical_asset}",
			sync_source=row.ome_sync_source or row.provider,
			last_synced_at=row.last_value_at,
			stale_after_seconds=row.stale_after_seconds or default,
		)
		for row in rows
	]


def _facility_assets() -> list[dict]:
	if not frappe.has_permission("Facility Asset", "read"):
		return []
	rows = frappe.get_list(
		"Facility Asset",
		filters={"disabled": 0, "out_of_service": 0},
		fields=["name", "title", *OME_FIELDS],
		limit_page_length=0,
	)
	paths: dict[str, set] = {}
	latest: dict[str, object] = {}
	stale: dict[str, int] = {}
	if rows and frappe.has_permission("Building Point", "read"):
		points = frappe.get_list(
			"Building Point",
			filters={"facility_asset": ("in", [r.name for r in rows]), "disabled": 0},
			fields=["facility_asset", "protocol", "last_value_at", "stale_after_minutes"],
			limit_page_length=0,
		)
		for p in points:
			if not p.protocol or p.protocol == "Manual":  # no automatic path from the asset
				continue
			paths.setdefault(p.facility_asset, set()).add(p.protocol)
			if p.last_value_at and (
				latest.get(p.facility_asset) is None or p.last_value_at > latest[p.facility_asset]
			):
				latest[p.facility_asset] = p.last_value_at
			if p.stale_after_minutes:
				seconds = int(p.stale_after_minutes) * 60
				stale[p.facility_asset] = min(stale.get(p.facility_asset, seconds), seconds)
	return [
		ome.descriptor(
			**_common(row, "Facility Asset", "Facility"),
			title=row.title,
			sync_source=row.ome_sync_source
			or (", ".join(sorted(paths[row.name])) if row.name in paths else None),
			last_synced_at=latest.get(row.name),
			stale_after_seconds=stale.get(row.name),
		)
		for row in rows
	]


COLLECTORS = {
	"Machine": _machines,
	"Signal Binding": _signal_bindings,
	"Facility Asset": _facility_assets,
}


def descriptors(doctype: str | None = None) -> list[dict]:
	if doctype and doctype not in COLLECTORS:
		frappe.throw(_("doctype must be one of {0}").format(", ".join(DOCTYPES)))
	out = []
	for name in [doctype] if doctype else DOCTYPES:
		out.extend(COLLECTORS[name]())
	return out


@frappe.whitelist()
def get_ome_descriptors(doctype: str | None = None) -> list[dict]:
	"""What each readable Machine, Signal Binding and Facility Asset twins, through which path, and
	when data last arrived."""
	return descriptors(doctype or None)


@frappe.whitelist()
def check_twin_conformance(doctype: str | None = None, stale_minutes: int | str | None = None) -> dict:
	"""Findings and a summary over the descriptors. ``stale_minutes`` sets the threshold for a
	record without one of its own (default 15)."""
	seconds = DEFAULT_STALE_SECONDS
	if stale_minutes is not None and stale_minutes != "":
		seconds = int(float(stale_minutes) * 60)
	return ome.check(descriptors(doctype or None), now=now_datetime(), stale_after_seconds=seconds)


def mcp_tools():
	"""The twin conformance tools for the MCP server (the `foames_mcp_tools` hook). Reads only."""
	from foames.foames_mcp.protocol import Tool

	doctype = {"type": "string", "description": "Only this DocType", "enum": list(DOCTYPES)}
	return [
		Tool(
			name="foames_get_ome_descriptors",
			title="Digital twin descriptors",
			description=DESCRIPTORS_TOOL,
			method="foames.foames_kernel.twin.get_ome_descriptors",
			input_schema={
				"type": "object",
				"properties": {"doctype": doctype},
				"additionalProperties": False,
			},
		),
		Tool(
			name="foames_check_twin_conformance",
			title="Digital twin conformance check",
			description=CONFORMANCE_TOOL,
			method="foames.foames_kernel.twin.check_twin_conformance",
			input_schema={
				"type": "object",
				"properties": {
					"doctype": doctype,
					"stale_minutes": {
						"type": "integer",
						"description": "Stale threshold for records without their own (default 15)",
						"minimum": 1,
					},
				},
				"additionalProperties": False,
			},
		),
	]
