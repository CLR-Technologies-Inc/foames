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

"""A site, building, floor, room, area, field or plot, as a tree. Building systems sit in a zone and
serve one; crop seasons are planted on one."""

import frappe
from frappe import _
from frappe.utils.nestedset import NestedSet

from foames.foames_agriculture.geo import BoundaryError, area_hectares


class FacilityZone(NestedSet):
	nsm_parent_field = "parent_facility_zone"

	def validate(self):
		inherited = getattr(super(), "validate", None)
		if inherited:
			inherited()
		try:
			self.boundary_area_ha = area_hectares(self.boundary) if self.boundary else 0
		except BoundaryError as exc:
			frappe.throw(_("Boundary: {0}").format(str(exc)), title=_("Invalid boundary"))
