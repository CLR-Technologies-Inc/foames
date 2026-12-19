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

"""The site's security configuration checked against IEC 62443-3-3, Part 11 and Annex 11, for the
operational qualification of FoaMES as a computerized system."""

from frappe import _

from foames.foames_validation.system_oq_api import run_security_checks


def execute(filters=None):  # skipcq: PYL-W0613 — Frappe report signature
	rows = run_security_checks()
	order = {"Fail": 0, "Warning": 1, "Not Checked": 2, "Pass": 3}
	rows.sort(key=lambda r: order.get(r["result"], 4))
	return columns(), rows


def columns():
	return [
		{"fieldname": "result", "label": _("Result"), "fieldtype": "Data", "width": 110},
		{"fieldname": "title", "label": _("Check"), "fieldtype": "Data", "width": 320},
		{"fieldname": "detail", "label": _("Found"), "fieldtype": "Data", "width": 360},
		{"fieldname": "reference", "label": _("Reference"), "fieldtype": "Data", "width": 260},
		{"fieldname": "key", "label": _("Key"), "fieldtype": "Data", "width": 130},
	]
