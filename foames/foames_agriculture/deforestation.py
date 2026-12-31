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

"""Deforestation-free lots on a site: the plot geolocation and readiness of a crop season or cattle
group for its EU Deforestation Regulation due diligence statement."""

import frappe
from frappe import _

from foames.foames_agriculture import eudr

LOT_DOCTYPES = ("Crop Season", "Livestock Group")


def _lot(doctype, name):
	"""The season or group, read with the user's permission."""
	if doctype not in LOT_DOCTYPES:
		frappe.throw(_("Deforestation-free lots are Crop Seasons and Livestock Groups"))
	doc = frappe.get_doc(doctype, name)
	doc.check_permission("read")
	return doc


def _zone_names(doc):
	"""The season's plots, or every zone the group was placed in, in order and once each."""
	rows = doc.plots if doc.doctype == "Crop Season" else doc.placements
	names = []
	for row in rows:
		if row.facility_zone and row.facility_zone not in names:
			names.append(row.facility_zone)
	return names


def _in_scope(doc):
	if doc.doctype == "Crop Season":
		return bool(doc.eudr_commodity), doc.eudr_commodity, False
	return doc.species == eudr.CATTLE, eudr.CATTLE, True


@frappe.whitelist(methods=["GET"])
def lot_geolocation(doctype: str, name: str):
	"""The lot's plots (or a cattle group's establishments) as the GeoJSON the EU information system
	imports, with what the lot still needs before its statement."""
	doc = _lot(doctype, name)
	in_scope, commodity, cattle = _in_scope(doc)
	names = _zone_names(doc)
	zones = {
		z.name: z
		for z in frappe.get_list(
			"Facility Zone",
			filters={"name": ["in", names]},
			fields=["name", "zone_name", "boundary", "boundary_area_ha"],
			limit_page_length=0,
		)
	}
	plots = [
		{
			"name": n,
			"title": zones[n].zone_name or n,
			"boundary": zones[n].boundary,
			"area_ha": zones[n].boundary_area_ha,
		}
		for n in names
		if n in zones
	]
	country = frappe.db.get_value("Country", doc.eudr_country, "code") if doc.eudr_country else None
	geojson, errors = eudr.lot_geolocation(plots, doc.eudr_producer, country, cattle)
	hidden = [n for n in names if n not in zones]
	if hidden:
		errors.append(_("{0} plots are not visible to you").format(len(hidden)))
	return {
		"lot": doc.lot_id,
		"commodity": commodity,
		"in_scope": in_scope,
		"geojson": geojson,
		"needs": eudr.readiness(doc.as_dict(), len(names), errors) if in_scope else [],
	}
