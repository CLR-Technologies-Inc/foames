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

"""Every deviation in one list, worst and oldest first, with its age, whether it is overdue, what it
happened to and where it was found, so a review board can work through them in one sitting."""

import frappe
from frappe import _
from frappe.utils import getdate, nowdate

from foames.foames_validation import deviations as dv
from foames.foames_validation.deviation_api import deviation_rows

RANK = {dv.CRITICAL: 0, dv.MAJOR: 1, dv.MINOR: 2}


def execute(filters=None):
	filters = frappe._dict(
		filters or {}
	)  # skipcq: PYL-W0212 -- frappe._dict is Frappe's attribute-access dict; the underscore is historical
	today = getdate(nowdate())
	query = {}
	for field in ("classification", "category", "machine"):
		if filters.get(field):
			query[field] = filters[field]
	if filters.get("status"):
		query["status"] = filters.status
	elif not filters.get("include_closed"):
		query["status"] = ("not in", dv.DEVIATION_FINAL)
	rows = deviation_rows(query, for_user=True)
	out = []
	for d in rows:
		days = dv.age_days(d["discovered_on"], today, d.get("closed_on"))
		out.append(
			{
				**d,
				"subject": dv.subject_of(d),
				"age_days": days,
				"age_bucket": dv.age_bucket(days),
				"overdue": 1 if dv.is_overdue(d, today) else 0,
			}
		)
	if filters.get("overdue_only"):
		out = [r for r in out if r["overdue"]]
	out.sort(key=lambda r: (-r["overdue"], RANK.get(r["classification"], 3), -(r["age_days"] or 0)))
	return columns(), out, None, chart(out)


def chart(rows):
	buckets = ("0-7 days", "8-30 days", "31-90 days", "Over 90 days")
	return {
		"data": {
			"labels": list(buckets),
			"datasets": [
				{
					"name": c,
					"values": [
						sum(1 for r in rows if r["classification"] == c and r["age_bucket"] == b)
						for b in buckets
					],
				}
				for c in dv.CLASSIFICATIONS
			],
		},
		"type": "bar",
		"barOptions": {"stacked": 1},
	}


def columns():
	return [
		{
			"fieldname": "name",
			"label": _("Deviation"),
			"fieldtype": "Link",
			"options": "Deviation",
			"width": 130,
		},
		{"fieldname": "title", "label": _("Title"), "fieldtype": "Data", "width": 240},
		{"fieldname": "classification", "label": _("Class"), "fieldtype": "Data", "width": 80},
		{"fieldname": "category", "label": _("Category"), "fieldtype": "Data", "width": 130},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 130},
		{"fieldname": "subject", "label": _("Subject"), "fieldtype": "Data", "width": 170},
		{"fieldname": "source_doctype", "label": _("Found On"), "fieldtype": "Data", "width": 140},
		{
			"fieldname": "source_name",
			"label": _("Source"),
			"fieldtype": "Dynamic Link",
			"options": "source_doctype",
			"width": 140,
		},
		{"fieldname": "discovered_on", "label": _("Discovered"), "fieldtype": "Date", "width": 100},
		{"fieldname": "due_on", "label": _("Due"), "fieldtype": "Date", "width": 100},
		{"fieldname": "age_days", "label": _("Age (Days)"), "fieldtype": "Int", "width": 90},
		{"fieldname": "overdue", "label": _("Overdue"), "fieldtype": "Check", "width": 80},
		{"fieldname": "capa", "label": _("CAPA"), "fieldtype": "Link", "options": "CAPA", "width": 120},
		{
			"fieldname": "concession",
			"label": _("Concession"),
			"fieldtype": "Link",
			"options": "Concession",
			"width": 120,
		},
	]
