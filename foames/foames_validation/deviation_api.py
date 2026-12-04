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

"""Reads over the deviation register for the review report, the scheduler and agents."""

from __future__ import annotations

import frappe
from frappe.utils import getdate, nowdate

from foames.foames_validation import deviations as dv

DEVIATION_FIELDS = [
	"name",
	"title",
	"classification",
	"category",
	"status",
	"discovered_on",
	"due_on",
	"overdue",
	"closed_on",
	"machine",
	"process_name",
	"source_doctype",
	"source_name",
	"capa",
	"concession",
	"investigator",
	"raised_by",
]


def _list(for_user: bool):
	if not for_user:
		return frappe.get_all

	def list_for_user(doctype, **kwargs):
		kwargs.setdefault("limit_page_length", 0)
		return frappe.get_list(doctype, **kwargs)

	return list_for_user


def deviation_rows(filters: dict | None = None, for_user: bool = False) -> list[dict]:
	return [
		dict(r)
		for r in _list(for_user)(
			"Deviation", filters=filters or {}, fields=DEVIATION_FIELDS, order_by="discovered_on asc"
		)
	]


def concession_rows(for_user: bool = False) -> list[dict]:
	rows = _list(for_user)(
		"Concession",
		filters={"docstatus": 1},
		fields=[
			"name",
			"title",
			"withdrawn",
			"in_use",
			"valid_from",
			"valid_until",
			"limit_quantity",
			"quantity_limit",
			"quantity_used",
		],
	)
	return [{**dict(r), "approved": True} for r in rows]


def capa_rows(for_user: bool = False) -> list[dict]:
	rows = _list(for_user)(
		"CAPA",
		filters={"status": ("not in", (dv.CAPA_CLOSED, dv.CAPA_CANCELLED))},
		fields=[
			"name",
			"title",
			"status",
			"owner_user",
			"due_on",
			"action_taken",
			"implemented_on",
			"effectiveness_due",
			"effectiveness_result",
		],
	)
	return [{**dict(r), "owner": r.owner_user} for r in rows]


@frappe.whitelist()
def get_deviation_summary(machine: str | None = None) -> dict:
	"""Open deviations by classification, status and age, how many are overdue, how many closed in
	the last 30 days and how long they took, the recurring subjects, and the active concessions and
	open CAPAs. Only records the caller may read are counted."""
	frappe.has_permission("Deviation", "read", throw=True)
	today = getdate(nowdate())
	rows = deviation_rows({"machine": machine} if machine else None, for_user=True)
	out = dv.summary(rows, today)
	out["recurring"] = dv.recurrences(rows, today)
	out["active_concessions"] = (
		sum(1 for c in concession_rows(for_user=True) if dv.concession_status(c, today) == dv.ACTIVE)
		if frappe.has_permission("Concession", "read")
		else None
	)
	out["open_capas"] = len(capa_rows(for_user=True)) if frappe.has_permission("CAPA", "read") else None
	return out
