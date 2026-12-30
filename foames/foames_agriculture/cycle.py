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

"""The farm cycle between plots and livestock: feed from a crop season or plot to a livestock group,
and manure from a group back onto a season or plot.

Pure: imports nothing from Frappe. Quantities are compared in kilograms; a transfer in another unit
keeps its own quantity and stays out of the kilogram totals.
"""

from datetime import date, timedelta

FEED, MANURE = "Feed", "Manure"

KG_PER_UNIT = {"kg": 1.0, "g": 0.001, "t": 1000.0, "tonne": 1000.0, "lb": 0.45359237}

NUTRIENTS = ("nitrogen_kg", "phosphorus_kg", "potassium_kg")


def _as_date(value):
	"""A date from a date, a datetime or an ISO string; None when empty."""
	if value in (None, ""):
		return None
	if isinstance(value, date):
		return value
	return date.fromisoformat(str(value)[:10])


def to_kg(quantity, uom):
	"""The quantity in kilograms, or None when the unit has no mass conversion."""
	factor = KG_PER_UNIT.get((uom or "kg").strip().lower())
	if factor is None:
		return None
	return round(float(quantity or 0) * factor, 3)


def transfer_errors(transfer, season_plots=()):
	"""Problems with a transfer, as messages. ``season_plots`` are the plots of its crop season; a plot
	named with a season must be one of them."""
	return [*_basic_errors(transfer), *_route_errors(transfer, season_plots), *_nutrient_errors(transfer)]


def _basic_errors(transfer):
	"""Type, group and quantity checks."""
	if transfer.get("transfer_type") not in (FEED, MANURE):
		yield "The transfer type must be Feed or Manure"
	if not transfer.get("livestock_group"):
		yield "A transfer names its livestock group"
	if float(transfer.get("quantity") or 0) <= 0:
		yield "The quantity must be more than 0"


def _route_errors(transfer, season_plots):
	"""Checks on where the feed comes from or where the manure goes."""
	kind = transfer.get("transfer_type")
	season, zone = transfer.get("crop_season"), transfer.get("facility_zone")
	if kind == FEED and not (season or zone or transfer.get("item")):
		yield "Feed comes from a crop season, a plot or a feed item"
	if kind == MANURE and not (season or zone):
		yield "Manure goes onto a crop season or a plot"
	if season and zone and zone not in (season_plots or ()):
		yield f"{zone} is not a plot of crop season {season}"


def _nutrient_errors(transfer):
	"""Nutrient amounts are zero or more."""
	for field in NUTRIENTS:
		if float(transfer.get(field) or 0) < 0:
			yield f"{field.split('_')[0].title()} cannot be negative"


def lots(transfer, season_lot=None, group_lot=None):
	"""The source and destination lots: feed runs from the season (or plot, or item) to the group,
	manure from the group to the season (or plot)."""
	field = season_lot or transfer.get("facility_zone")
	if transfer.get("transfer_type") == FEED:
		return field or transfer.get("item"), group_lot
	return group_lot, field


def raw_manure_warning(transfer_date, composted, season_end, interval_days):
	"""A message when raw manure goes onto a season closer to its end (its harvest) than the plan's
	interval allows, else None. Composted manure and plans without an interval pass."""
	interval = int(interval_days or 0)
	applied, end = _as_date(transfer_date), _as_date(season_end)
	if composted or interval <= 0 or not applied or not end:
		return None
	earliest_harvest = applied + timedelta(days=interval)
	if earliest_harvest <= end:
		return None
	return (
		f"Raw manure applied on {applied.isoformat()} needs {interval} days before harvest, "
		f"until {earliest_harvest.isoformat()}; the season ends on {end.isoformat()}. "
		"Compost it, apply it to another plot or plan the harvest after that date."
	)


def _zero():
	"""Empty totals for one field."""
	return {"transfers": 0, "kg": 0.0, **{n: 0.0 for n in NUTRIENTS}}


def _add(totals, transfer):
	"""Adds a transfer's kilograms and nutrients to a set of totals."""
	totals["transfers"] += 1
	totals["kg"] = round(totals["kg"] + float(transfer.get("quantity_kg") or 0), 3)
	for n in NUTRIENTS:
		totals[n] = round(totals[n] + float(transfer.get(n) or 0), 3)


def _field_key(transfer):
	"""The record a transfer counts against: its crop season, else its plot."""
	season = transfer.get("crop_season")
	return ("Crop Season", season) if season else ("Facility Zone", transfer.get("facility_zone"))


def cycle_summary(transfers, season_areas=None, zone_areas=None):
	"""Totals of a set of transfers.

	``groups``: per livestock group, the feed received from the farm's own seasons and plots, the
	feed bought in (an item with no season or plot), the share of feed grown on the farm and the
	manure the group returned. ``fields``: per crop season (or plot without a season), the manure and
	nutrients applied, per hectare where the area is known, and the feed taken off it."""
	groups, fields = {}, {}
	for t in transfers:
		_add_to_group(groups, t)
		if t.get("crop_season") or t.get("facility_zone"):
			field = fields.setdefault(_field_key(t), {"manure": _zero(), "feed": _zero()})
			_add(field["feed" if t.get("transfer_type") == FEED else "manure"], t)
	for group in groups.values():
		feed = group["farm_feed_kg"] + group["bought_feed_kg"]
		group["farm_feed_share"] = round(group["farm_feed_kg"] / feed, 3) if feed else None
	areas = {"Crop Season": season_areas or {}, "Facility Zone": zone_areas or {}}
	rows = [
		_field_row(doctype, name, totals, float(areas[doctype].get(name) or 0))
		for (doctype, name), totals in sorted(fields.items(), key=lambda kv: (kv[0][0], kv[0][1] or ""))
	]
	return {"groups": groups, "fields": rows}


def _add_to_group(groups, transfer):
	"""Adds a transfer to its livestock group's feed and manure totals."""
	group = groups.setdefault(
		transfer["livestock_group"],
		{"farm_feed_kg": 0.0, "bought_feed_kg": 0.0, "manure_kg": 0.0, "transfers": 0},
	)
	group["transfers"] += 1
	own = bool(transfer.get("crop_season") or transfer.get("facility_zone"))
	if transfer.get("transfer_type") == FEED:
		key = "farm_feed_kg" if own else "bought_feed_kg"
	else:
		key = "manure_kg"
	group[key] = round(group[key] + float(transfer.get("quantity_kg") or 0), 3)


def _field_row(doctype, name, totals, area):
	"""One field's totals as a row, with per-hectare values when the area is known."""
	manure = totals["manure"]
	row = {
		"doctype": doctype,
		"name": name,
		"area_ha": area,
		"manure_kg": manure["kg"],
		"feed_out_kg": totals["feed"]["kg"],
		**{n: manure[n] for n in NUTRIENTS},
	}
	if area > 0:
		row["manure_kg_per_ha"] = round(manure["kg"] / area, 1)
		for n in NUTRIENTS:
			row[f"{n}_per_ha"] = round(manure[n] / area, 2)
	return row
