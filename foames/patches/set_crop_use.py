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

"""Give crop plans and seasons from before crop use their Use: plans without one grow a Harvest crop, and
each season copies the Use of its plan."""

import frappe


def execute():
	if not frappe.db.table_exists("Crop Plan") or not frappe.db.table_exists("Crop Season"):
		return
	for name in frappe.get_all("Crop Plan", filters={"crop_use": ("is", "not set")}, pluck="name"):
		frappe.db.set_value("Crop Plan", name, "crop_use", "Harvest", update_modified=False)
	uses = dict(frappe.get_all("Crop Plan", fields=["name", "crop_use"], as_list=True))
	for row in frappe.get_all("Crop Season", fields=["name", "crop_plan", "crop_use"]):
		use = uses.get(row.crop_plan) or "Harvest"
		if row.crop_use != use:
			frappe.db.set_value("Crop Season", row.name, "crop_use", use, update_modified=False)
