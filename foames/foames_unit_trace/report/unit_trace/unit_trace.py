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
readings with how many fell outside the machine's control limits or the spec."""

import frappe
from frappe import _
from frappe.utils import add_days, get_datetime, getdate, nowdate

from foames.foames_unit_trace import trace

MAX_UNITS_WITH_MEASUREMENTS = 200


def execute(filters=None):
	filters = frappe._dict(filters or {})
	to_date = getdate(filters.to_date or nowdate())
	from_date = getdate(filters.from_date or add_days(to_date, -7))
	since, until = get_datetime(from_date), get_datetime(add_days(to_date, 1))
	rows: dict[str, dict] = {}

	call_filters = [["started_on", ">=", since], ["started_on", "<", until], ["unit_key", "is", "set"]]
	if filters.unit_type:
		call_filters.append(["unit_type", "=", filters.unit_type])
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

	visit_filters = [["started_on", "<", until]]
	if filters.unit_type:
		visit_filters.append(["unit_type", "=", filters.unit_type])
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

	data = sorted(rows.values(), key=lambda r: (-(r["cost"] or 0), r["unit_key"]))
	measured = 0
	for row in data:
		if filters.include_measurements and measured < MAX_UNITS_WITH_MEASUREMENTS:
			ledger = trace.unit_trace(row["unit_type"], row["unit_id"])["ledger"]
			row.update(
				readings=ledger["readings"],
				out_of_control=ledger["out_of_control"],
				out_of_spec=ledger["out_of_spec"],
			)
			measured += 1
		row["models"] = ", ".join(sorted(m for m in row["models"] if m))
		row["machines"] = ", ".join(sorted(row["machines"]))
		row["cost"] = round(row["cost"], 6)
	summary = [
		{"label": _("Units"), "value": len(data), "datatype": "Int"},
		{"label": _("AI Calls"), "value": sum(r["ai_calls"] for r in data), "datatype": "Int"},
		{"label": _("Tokens"), "value": sum(r["total_tokens"] for r in data), "datatype": "Int"},
		{"label": _("Cost (USD)"), "value": round(sum(r["cost"] for r in data), 4), "datatype": "Float"},
	]
	return columns(bool(filters.include_measurements)), data, None, None, summary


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
		]
	return cols
