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

"""Livestock groups: head counts, Tropical Livestock Units, where a group is placed, stocking rates and
the findings for people to act on.

Pure: imports nothing from Frappe. A placement runs from its first date to its last date inclusive; a
placement without a last date is still in use.
"""

from datetime import date
from itertools import pairwise

from foames.foames_agriculture.crops import overdue_tasks

ACTIVE, CLOSED = "Active", "Closed"
GRAZING, HOUSING = "Grazing", "Housing"

# Animal statuses; only Active animals count towards the head count.
ANIMAL_ACTIVE = "Active"

# Tropical Livestock Units per head, one TLU being an animal of 250 kg live weight (Jahnke, 1982,
# Livestock Production Systems and Livestock Development in Tropical Africa). A group may set its own
# factor, for example from a local survey, and species without a listed factor take 0 until it does.
TLU_PER_HEAD = {
	"Camel": 1.0,
	"Cattle": 0.7,
	"Horse": 0.8,
	"Mule": 0.7,
	"Donkey": 0.5,
	"Pig": 0.2,
	"Sheep": 0.1,
	"Goat": 0.1,
	"Poultry": 0.01,
}


def _as_date(value):
	"""A date from a date, a datetime or an ISO string; None when empty."""
	if value in (None, ""):
		return None
	if isinstance(value, date):
		return value
	return date.fromisoformat(str(value)[:10])


def tlu_factor(species, override=None):
	"""TLU per head: the group's own factor when set, else the species' listed factor, else 0."""
	if override:
		return float(override)
	return TLU_PER_HEAD.get(species or "", 0.0)


def head_count(animals, entered=None):
	"""Active animals when the group lists its animals, else the head count people entered."""
	if animals:
		return sum(1 for a in animals if (a.get("status") or ANIMAL_ACTIVE) == ANIMAL_ACTIVE)
	return max(int(entered or 0), 0)


def _repeated(seen, key):
	"""Whether ``key`` is already in ``seen``; adds it."""
	if key in seen:
		return True
	seen.add(key)
	return False


def animal_errors(animals):
	"""Problems with a group's animal rows, as messages: missing or repeated active tags, a national ID
	listed twice in one scheme, a status date before birth."""
	errors = []
	seen, national = set(), set()
	for i, animal in enumerate(animals, start=1):
		tag = (animal.get("tag_id") or "").strip()
		if not tag:
			errors.append(f"Animal row {i}: the tag is required")
			continue
		if (animal.get("status") or ANIMAL_ACTIVE) == ANIMAL_ACTIVE:
			errors.extend(_active_animal_errors(animal, tag, seen, national))
		born, changed = _as_date(animal.get("birth_date")), _as_date(animal.get("status_date"))
		if born and changed and changed < born:
			errors.append(f"Animal {tag}: the status date falls before the birth date")
	return errors


def _active_animal_errors(animal, tag, seen, national):
	"""A repeated tag or national ID among a group's active animals."""
	errors = []
	if _repeated(seen, tag.casefold()):
		errors.append(f"Animal {tag} is listed twice")
	national_id = (animal.get("national_id") or "").strip()
	scheme = (animal.get("id_scheme") or "").strip().casefold()
	if national_id and _repeated(national, (scheme, national_id.casefold())):
		errors.append(f"Animal {tag}: national ID {national_id} is listed twice")
	return errors


def _span(row):
	"""A placement's from and to dates."""
	return _as_date(row.get("from_date")), _as_date(row.get("to_date"))


def placement_errors(placements):
	"""Problems with a group's placements, as messages. A group has one grazing and one housing zone
	at a time, so a herd can graze a plot by day and sleep in its shed at night."""
	errors = []
	for i, row in enumerate(placements, start=1):
		first, last = _span(row)
		zone = row.get("facility_zone") or f"row {i}"
		if not first:
			errors.append(f"{zone}: the from date is required")
		elif last and last < first:
			errors.append(f"{zone}: the to date must be on or after the from date")
		if int(row.get("head_count") or 0) < 0:
			errors.append(f"{zone}: the head count cannot be negative")
	dated = [r for r in placements if _span(r)[0]]
	for kind in (GRAZING, HOUSING):
		rows = sorted(
			(r for r in dated if (r.get("placement_type") or GRAZING) == kind), key=lambda r: _span(r)[0]
		)
		for before, after in pairwise(rows):
			end = _span(before)[1]
			if end is None or end >= _span(after)[0]:
				errors.append(
					f"{kind} at {before.get('facility_zone')} and {after.get('facility_zone')} overlap; "
					"end the first before the next begins"
				)
	return errors


def current_placements(placements, today):
	"""The placements in use on ``today``, grazing first."""
	today = _as_date(today)
	rows = []
	for row in placements:
		first, last = _span(row)
		if first and first <= today and (last is None or last >= today):
			rows.append(row)
	return sorted(rows, key=lambda r: (r.get("placement_type") or GRAZING) != GRAZING)


def stocking_rate(tlu, area_ha):
	"""TLU per hectare, rounded to two places; 0 when the area is unknown."""
	area = float(area_ha or 0)
	if area <= 0:
		return 0.0
	return round(float(tlu or 0) / area, 2)


def findings(groups, today):
	"""Agent Suggestion findings for Active livestock groups.

	``groups`` is an iterable of dicts with ``name``, ``title``, ``status``, ``tasks`` (as in a crop
	season) and ``placements`` (``facility_zone``, ``placement_type``, ``from_date``, ``to_date``).
	An open care task past its planned end raises a Warning; a group with placements and none in use
	today raises an Info to record where it is now."""
	today = _as_date(today)
	out = []
	for group in groups:
		if group.get("status") != ACTIVE:
			continue
		out.extend(overdue_tasks(group, today, doctype="Livestock Group", rule="livestock-overdue"))
		out.extend(_unplaced(group, today))
	return out


def _unplaced(group, today):
	"""A finding when an active group has placements but none covers today."""
	placements = [p for p in group.get("placements") or [] if _span(p)[0]]
	if not placements or current_placements(placements, today):
		return
	started = [p for p in placements if _span(p)[0] <= today]
	if not started:
		return
	last = max(started, key=lambda p: _span(p)[1] or today)
	name, title = group["name"], group.get("title") or group["name"]
	ended = _span(last)[1]
	yield {
		"rule_key": f"livestock-unplaced:{name}:{ended.isoformat()}",
		"title": f"{title} has no current placement",
		"category": "Schedule",
		"severity": "Info",
		"suggestion": (
			f"The last placement, at {last.get('facility_zone')}, ended on {ended.isoformat()}. "
			"Record the pasture, plot or housing the group uses now."
		),
		"reference_doctype": "Livestock Group",
		"reference_name": name,
		"evidence": {
			"zone": last.get("facility_zone"),
			"ended": ended.isoformat(),
			"today": today.isoformat(),
		},
	}
