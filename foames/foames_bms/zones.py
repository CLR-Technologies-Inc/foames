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

"""Facility Zone tree helpers."""

import frappe


def zone_and_children(zone: str) -> list[str]:
	"""A zone and every zone below it in the tree."""
	bounds = frappe.db.get_value("Facility Zone", zone, ["lft", "rgt"], as_dict=True)
	if not bounds:
		return [zone]
	return frappe.get_all(
		"Facility Zone",
		filters={"lft": (">=", bounds.lft), "rgt": ("<=", bounds.rgt)},
		pluck="name",
	)
