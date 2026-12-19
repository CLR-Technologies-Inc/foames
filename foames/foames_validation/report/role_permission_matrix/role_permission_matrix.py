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

"""Every permission rule on the FoaMES DocTypes, as the evidence an OQ compares with the approved
role matrix."""

import frappe
from frappe import _

from foames.foames_validation.system_oq_api import get_role_matrix


def execute(filters=None):
	filters = frappe._dict(
		filters or {}
	)  # skipcq: PYL-W0212 -- frappe._dict is Frappe's attribute-access dict; the underscore is historical
	rows = get_role_matrix()
	if filters.get("role"):
		rows = [r for r in rows if r["role"] == filters.role]
	if filters.get("doctype"):
		rows = [r for r in rows if r["doctype"] == filters.doctype]
	return columns(), rows


def columns():
	return [
		{
			"fieldname": "doctype",
			"label": _("DocType"),
			"fieldtype": "Link",
			"options": "DocType",
			"width": 220,
		},
		{"fieldname": "module", "label": _("Module"), "fieldtype": "Data", "width": 160},
		{"fieldname": "role", "label": _("Role"), "fieldtype": "Link", "options": "Role", "width": 200},
		{"fieldname": "permlevel", "label": _("Level"), "fieldtype": "Int", "width": 60},
		{"fieldname": "if_owner", "label": _("Only If Owner"), "fieldtype": "Check", "width": 110},
		{"fieldname": "rights", "label": _("Rights"), "fieldtype": "Data", "width": 380},
		{"fieldname": "source", "label": _("Source"), "fieldtype": "Data", "width": 100},
	]
