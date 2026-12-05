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


"""Unit Trace: AI use and metrology per produced unit. One row per unit with AI calls or machine
visits in the period: calls, tokens, cost, failed calls, machines visited and, when asked, the unit's
readings with how many fell outside the machine's control limits or the spec. Calls and visits
are counted within the period; readings cover each unit's whole history."""

import frappe
from frappe import _
from frappe.utils import add_days, get_datetime, getdate, nowdate

from foames.foames_unit_trace import trace

MAX_UNITS_MEASURED = 200


def execute(filters=None):
	filters = frappe._dict(filters or {})
	to_date = getdate(filters.to_date or nowdate())
	from_date = getdate(filters.from_date or add_days(to_date, -7))
	since, until = get_datetime(from_date), get_datetime(add_days(to_date, 1))
	rows: dict[str, dict] = {}
	_add_calls(rows, since, until, filters.unit_type)
	_add_visits(rows, since, until, filters.unit_type)

	data = sorted(rows.values(), key=lambda r: (-(r["cost"] or 0), r["unit_key"]))
	if filters.include_measurements:
		_add_measurements(data)
	for row in data:
		row["models"] = ", ".join(sorted(m for m in row["models"] if m))
		row["machines"] = ", ".join(sorted(row["machines"]))
		row["cost"] = round(row["cost"], 6)
	summary = [
		{"label": _("Units"), "value": len(data), "datatype": "Int"},
		{"label": _("AI Calls"), "value": sum(r["ai_calls"] for r in data), "datatype": "Int"},
		{"label": _("Tokens"), "value": sum(r["total_tokens"] for r in data), "datatype": "Int"},
		{"label": _("Cost (USD)"), "value": round(sum(r["cost"] for r in data), 4), "datatype": "Float"},
	]
	message = _measurement_notice(data) if filters.include_measurements else None
	return columns(bool(filters.include_measurements)), data, message, None, summary


def _measurement_notice(data):
	"""A line above the report when some units' measurement counts are partial or not looked up."""
	partial = sum(1 for r in data if r.get("measurements") == _("Partial"))
	skipped = max(0, len(data) - MAX_UNITS_MEASURED)
	if not (partial or skipped):
		return None
	notice = _("Measurement counts are partial for {0} units and not looked up for {1} units.")
	return notice.format(partial, skipped) + " " + _("Narrow the period or unit type for complete counts.")


def _add_calls(rows, since, until, unit_type):
	call_filters = [["started_on", ">=", since], ["started_on", "<", until], ["unit_key", "is", "set"]]
	if unit_type:
		call_filters.append(["unit_type", "=", unit_type])
	for call in frappe.get_list(
		"AI Call Record",
		filters=call_filters,
		fields=["unit_key", "unit_type", "unit_id", "status", "total_tokens", "cost", "model", "started_on"],
		limit_page_length=0,
	):
		row = _row(rows, call)
		row["ai_calls"] += 1
		row["failed_calls"] += 1 if call.status == "Failed" else 0
		row["total_tokens"] += call.total_tokens or 0
		row["cost"] += call.cost or 0
		row["models"].add(call.model or "")
		row["last_activity"] = max(row["last_activity"] or call.started_on, call.started_on)


def _add_visits(rows, since, until, unit_type):
	visit_filters = [["started_on", "<", until]]
	if unit_type:
		visit_filters.append(["unit_type", "=", unit_type])
	for visit in frappe.get_list(
		"Unit Visit",
		filters=visit_filters,
		or_filters=[["ended_on", "is", "not set"], ["ended_on", ">=", since]],
		fields=["unit_key", "unit_type", "unit_id", "machine", "started_on"],
		limit_page_length=0,
	):
		row = _row(rows, visit)
		row["machines"].add(visit.machine)
		row["last_activity"] = max(row["last_activity"] or visit.started_on, visit.started_on)


def _add_measurements(data):
	"""Readings over each unit's whole history, for the first MAX_UNITS_MEASURED units by cost.
	The Measurements column says when a unit's counts are partial or were not looked up."""
	for index, row in enumerate(data):
		if index >= MAX_UNITS_MEASURED:
			row["measurements"] = _("Not looked up (first {0} units only)").format(MAX_UNITS_MEASURED)
			continue
		result = trace.unit_trace(row["unit_type"], row["unit_id"])
		ledger = result["ledger"]
		row.update(
			readings=ledger["readings"],
			out_of_control=ledger["out_of_control"],
			out_of_spec=ledger["out_of_spec"],
			measurements=_("Partial") if result["truncated"] else _("Complete"),
		)


def _row(rows, rec):
	return rows.setdefault(
		rec.unit_key,
		{
			"unit_key": rec.unit_key,
			"unit_type": rec.unit_type,
			"unit_id": rec.unit_id,
			"ai_calls": 0,
			"failed_calls": 0,
			"total_tokens": 0,
			"cost": 0.0,
			"models": set(),
			"machines": set(),
			"last_activity": None,
		},
	)


def columns(with_measurements: bool):
	cols = [
		{"fieldname": "unit_key", "label": _("Unit"), "fieldtype": "Data", "width": 180},
		{"fieldname": "unit_type", "label": _("Type"), "fieldtype": "Data", "width": 90},
		{"fieldname": "ai_calls", "label": _("AI Calls"), "fieldtype": "Int", "width": 90},
		{"fieldname": "failed_calls", "label": _("Failed"), "fieldtype": "Int", "width": 80},
		{"fieldname": "total_tokens", "label": _("Tokens"), "fieldtype": "Int", "width": 100},
		{"fieldname": "cost", "label": _("Cost (USD)"), "fieldtype": "Float", "precision": 6, "width": 110},
		{"fieldname": "models", "label": _("Models"), "fieldtype": "Data", "width": 180},
		{"fieldname": "machines", "label": _("Machines"), "fieldtype": "Data", "width": 180},
		{"fieldname": "last_activity", "label": _("Last Activity"), "fieldtype": "Datetime", "width": 160},
	]
	if with_measurements:
		cols += [
			{"fieldname": "readings", "label": _("Readings"), "fieldtype": "Int", "width": 90},
			{"fieldname": "out_of_control", "label": _("Out of Control"), "fieldtype": "Int", "width": 110},
			{"fieldname": "out_of_spec", "label": _("Out of Spec"), "fieldtype": "Int", "width": 100},
			{"fieldname": "measurements", "label": _("Measurements"), "fieldtype": "Data", "width": 200},
		]
	return cols
