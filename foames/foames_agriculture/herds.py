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

"""Livestock on a site: starting a care task as a work-instruction run, the farm cycle summary of feed
and manure, and the daily livestock check."""

import frappe
from frappe.utils import flt, getdate, nowdate

from foames.foames_agriculture import cycle, livestock
from foames.foames_agriculture.locks import hold_farm_lock
from foames.foames_agriculture.seasons import start_row_task

AGENT = "foames-agriculture"


@frappe.whitelist(methods=["POST"])
def start_care_task(group: str, task: str | int, machine: str | None = None) -> dict:
	"""Start a livestock group's care task as a run of its work instruction, and link the run.

	``task`` is the task row's name or its row number. Needs read on the group and create on Work
	Instruction Run, like a season task. A Stopped task starts again with a new run."""
	doc, row, run = start_row_task("Livestock Group", group, task, machine, (livestock.ACTIVE,))
	return {"group": doc.name, "task": row.idx, "run": run}


@frappe.whitelist()
def farm_cycle(
	from_date: str | None = None,
	to_date: str | None = None,
	livestock_group: str | None = None,
	crop_season: str | None = None,
) -> dict:
	"""Feed and manure totals for the Farm Transfers the user can read: per livestock group, the feed
	from the farm's own plots and bought in and the manure returned; per crop season or plot, the
	manure and nutrients applied (per hectare where the area is known) and the feed taken off."""
	filters = {}
	if from_date and to_date:
		filters["transfer_date"] = ["between", [getdate(from_date), getdate(to_date)]]
	elif from_date:
		filters["transfer_date"] = [">=", getdate(from_date)]
	elif to_date:
		filters["transfer_date"] = ["<=", getdate(to_date)]
	if livestock_group:
		filters["livestock_group"] = livestock_group
	if crop_season:
		filters["crop_season"] = crop_season
	transfers = frappe.get_list(
		"Farm Transfer",
		filters=filters,
		fields=[
			"transfer_type",
			"livestock_group",
			"crop_season",
			"facility_zone",
			"quantity_kg",
			*cycle.NUTRIENTS,
		],
		limit_page_length=0,
	)
	seasons = sorted({t.crop_season for t in transfers if t.crop_season})
	zones = sorted({t.facility_zone for t in transfers if t.facility_zone and not t.crop_season})
	# Areas come from the seasons and zones the user can read; others get totals without per-hectare rates.
	read_seasons = frappe.has_permission("Crop Season", "read")
	read_zones = frappe.has_permission("Facility Zone", "read")
	season_areas = (
		dict(
			frappe.get_list(
				"Crop Season",
				filters={"name": ["in", seasons]},
				fields=["name", "total_area_ha"],
				as_list=True,
				limit_page_length=0,
			)
		)
		if seasons and read_seasons
		else {}
	)
	zone_areas = {}
	if zones and read_zones:
		for zone in frappe.get_list(
			"Facility Zone",
			filters={"name": ["in", zones]},
			fields=["name", "boundary_area_ha", "floor_area"],
			limit_page_length=0,
		):
			zone_areas[zone.name] = flt(zone.boundary_area_ha) or flt(zone.floor_area) / 10000.0
	summary = cycle.cycle_summary(transfers, season_areas, zone_areas)
	summary.update({"from_date": from_date, "to_date": to_date, "transfers": len(transfers)})
	return summary


def active_groups():
	"""Active livestock groups with their care tasks and placements, as the pure findings read them."""
	groups = frappe.get_all(
		"Livestock Group",
		filters={"status": livestock.ACTIVE},
		fields=["name", "group_name", "status"],
	)
	for group in groups:
		group["title"] = group.pop("group_name")
		group["tasks"] = frappe.get_all(
			"Crop Season Task",
			filters={"parenttype": "Livestock Group", "parent": group["name"]},
			fields=["name", "idx", "task_name", "planned_start", "planned_end", "status"],
			order_by="idx asc",
		)
		group["placements"] = frappe.get_all(
			"Livestock Placement",
			filters={"parenttype": "Livestock Group", "parent": group["name"]},
			fields=["facility_zone", "placement_type", "from_date", "to_date", "stocking_rate"],
			order_by="idx asc",
		)
	return groups


def refresh_current_placements(groups, today):
	"""Set each group's current zone and stocking rate for ``today``, so a placement that starts or ends
	shows on the group without anyone saving it. Each group's status, ``tasks`` and ``placements`` become
	the rows read under its lock; returns the groups still active then."""
	# The farm lock first, as every season and group save takes it, then each group's row.
	hold_farm_lock()
	active = []
	for group in groups:
		# Lock the group first and read its placements again with a locking read, which reads the
		# current rows rather than the transaction's snapshot, so a save that lands during the check
		# keeps the zone and rate it wrote.
		stored = frappe.db.get_value(
			"Livestock Group",
			group["name"],
			["status", "current_zone", "current_stocking_rate"],
			as_dict=True,
			for_update=True,
		)
		if not stored or stored.status != livestock.ACTIVE:
			continue
		group["status"] = stored.status
		task = frappe.qb.DocType("Crop Season Task")
		group["tasks"] = (
			frappe.qb.from_(task)
			.select(task.name, task.idx, task.task_name, task.planned_start, task.planned_end, task.status)
			.where(task.parenttype == "Livestock Group")
			.where(task.parent == group["name"])
			.orderby(task.idx)
			.for_update()
			.run(as_dict=True)
		)
		placement = frappe.qb.DocType("Livestock Placement")
		placements = (
			frappe.qb.from_(placement)
			.select(
				placement.facility_zone,
				placement.placement_type,
				placement.from_date,
				placement.to_date,
				placement.stocking_rate,
			)
			.where(placement.parenttype == "Livestock Group")
			.where(placement.parent == group["name"])
			.orderby(placement.idx)
			.for_update()
			.run(as_dict=True)
		)
		# The findings read these rows too, so the suggestion and the current zone agree.
		group["placements"] = placements
		current = livestock.current_placements(placements, today)
		zone = current[0]["facility_zone"] if current else None
		rate = flt(current[0].get("stocking_rate")) if current else 0
		if stored.current_zone != zone or flt(stored.current_stocking_rate) != rate:
			frappe.db.set_value(
				"Livestock Group",
				group["name"],
				{"current_zone": zone, "current_stocking_rate": rate},
				update_modified=False,
			)
		active.append(group)
	return active


def check_livestock():
	"""Daily: refresh each group's current placement, and raise suggestions for overdue care tasks and
	for active groups whose last placement has ended with no current placement."""
	from foames.foames_mes.doctype.agent_suggestion.agent_suggestion import raise_suggestions

	today = nowdate()
	groups = refresh_current_placements(active_groups(), today)
	return raise_suggestions(livestock.findings(groups, today), agent=AGENT)
