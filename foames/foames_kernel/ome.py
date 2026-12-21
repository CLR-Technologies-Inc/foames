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

"""Observable manufacturing element (OME) descriptors and the twin conformance check. Pure: no Frappe.

ISO 23247 calls the physical things a manufacturing digital twin represents observable
manufacturing elements: personnel, equipment, material, process, facility, environment, product
and supporting documents (ISO 23247-1 clause 4.4, ISO 23247-3 clause 5). FoaMES records that
represent one (a Machine, a Signal Binding, a Facility Asset) carry a small descriptor:

* ``ome_type``: which of those kinds the record represents;
* ``identifier``: the element's own identifier (asset tag, serial number), else the record name;
* ``sync_source``: the device communication path that keeps the record current;
* ``last_synced_at``: when data last arrived over that path;
* ``twin_level``: Digital Model, Digital Shadow or Digital Twin.

The twin levels follow the published classification of Kritzinger et al. (2018): a digital model
is kept by hand, a digital shadow receives data from the physical element automatically, and a
digital twin exchanges data automatically in both directions. A level someone declared on the
record is kept; otherwise it is Digital Shadow when a sync source exists and Digital Model when
none does. FoaMES never declares Digital Twin on its own, because FoaMES writes to equipment only
through a person (see the read-only gate).

``check()`` lists what keeps each descriptor from a complete picture: no device communication
path, no data received yet, data older than the stale threshold, and no cross-system link where
the record supports one.
"""

from __future__ import annotations

from datetime import datetime

OME_TYPES = (
	"Personnel",
	"Equipment",
	"Material",
	"Process",
	"Facility",
	"Environment",
	"Product",
	"Supporting Document",
)
DIGITAL_MODEL = "Digital Model"
DIGITAL_SHADOW = "Digital Shadow"
DIGITAL_TWIN = "Digital Twin"
TWIN_LEVELS = (DIGITAL_MODEL, DIGITAL_SHADOW, DIGITAL_TWIN)

# Finding rules, with their severity and the ISO 23247 clause each one relates to.
RULES = {
	"no-sync-source": ("Warning", "ISO 23247-2 5.3.2 (device communication entity)"),
	"never-synced": ("Warning", "ISO 23247-1 5.3.13 (synchronization)"),
	"stale": ("Warning", "ISO 23247-1 5.3.13 (synchronization)"),
	"no-cross-system-link": ("Info", "ISO 23247-2 5.3.5 (cross-system entity)"),
}


def _parse(value) -> datetime | None:
	if value in (None, ""):
		return None
	if isinstance(value, datetime):
		return value
	text = str(value).strip().replace("T", " ")
	for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
		try:
			return datetime.strptime(text, fmt)
		except ValueError:
			continue
	return None


def twin_level(declared: str | None, *, has_sync_source: bool) -> str:
	"""The declared level when it is a known one; otherwise derived from the data path."""
	if declared in TWIN_LEVELS:
		return declared
	return DIGITAL_SHADOW if has_sync_source else DIGITAL_MODEL


def descriptor(
	*,
	doctype: str,
	name: str,
	ome_type: str | None = None,
	identifier: str | None = None,
	sync_source: str | None = None,
	last_synced_at=None,
	declared_level: str | None = None,
	default_type: str = "Equipment",
	cross_system_links: list[str] | None = None,
	title: str | None = None,
	stale_after_seconds: int | None = None,
) -> dict:
	"""One record's descriptor. ``cross_system_links`` is None where the record has no place for
	a link to another system, and a (possibly empty) list where it has."""
	sync_source = (sync_source or "").strip() or None
	last = _parse(last_synced_at)
	return {
		"doctype": doctype,
		"name": name,
		"title": title or name,
		"ome_type": ome_type if ome_type in OME_TYPES else default_type,
		"identifier": (identifier or "").strip() or name,
		"sync_source": sync_source,
		"last_synced_at": last.strftime("%Y-%m-%d %H:%M:%S") if last else None,
		"twin_level": twin_level(declared_level, has_sync_source=bool(sync_source)),
		"level_declared": declared_level in TWIN_LEVELS,
		"cross_system_links": None if cross_system_links is None else [x for x in cross_system_links if x],
		"stale_after_seconds": int(stale_after_seconds) if stale_after_seconds else None,
	}


def _finding(rule: str, d: dict, message: str) -> dict:
	severity, clause = RULES[rule]
	return {
		"rule": rule,
		"severity": severity,
		"clause": clause,
		"doctype": d["doctype"],
		"name": d["name"],
		"ome_type": d["ome_type"],
		"message": message,
	}


def findings_for(d: dict, *, now: datetime, stale_after_seconds: int) -> list[dict]:
	out = []
	what = f"{d['doctype']} {d['name']}"
	last = _parse(d["last_synced_at"])
	if not d["sync_source"]:
		if d["twin_level"] != DIGITAL_MODEL:
			out.append(
				_finding(
					"no-sync-source", d, f"{what} is declared {d['twin_level']} but names no sync source"
				)
			)
		elif not d["level_declared"]:
			out.append(_finding("no-sync-source", d, f"{what} has no device communication path"))
	elif last is None:
		out.append(_finding("never-synced", d, f"{what} has not received data from {d['sync_source']}"))
	else:
		age = (now - last).total_seconds()
		limit = d.get("stale_after_seconds") or stale_after_seconds
		if limit and age > limit:
			out.append(_finding("stale", d, f"{what} last received data {int(age // 60)} minutes ago"))
	if d["cross_system_links"] is not None and not d["cross_system_links"]:
		out.append(
			_finding("no-cross-system-link", d, f"{what} has no link to an ERP or other system record")
		)
	return out


def check(descriptors: list[dict], *, now: datetime, stale_after_seconds: int) -> dict:
	"""Findings and a summary for a list of descriptors. A descriptor's own stale threshold wins
	over ``stale_after_seconds``.

	A record declared Digital Model on purpose is complete without a sync source: it is kept by
	hand. Everything else is expected to have a path, data on it, and fresh data."""
	findings = []
	by_type: dict[str, int] = {}
	by_level: dict[str, int] = {}
	complete = 0
	for d in descriptors:
		found = findings_for(d, now=now, stale_after_seconds=stale_after_seconds)
		findings.extend(found)
		if not found:
			complete += 1
		by_type[d["ome_type"]] = by_type.get(d["ome_type"], 0) + 1
		by_level[d["twin_level"]] = by_level.get(d["twin_level"], 0) + 1
	return {
		"as_of": now.strftime("%Y-%m-%d %H:%M:%S"),
		"stale_after_seconds": stale_after_seconds,
		"summary": {
			"elements": len(descriptors),
			"complete": complete,
			"by_ome_type": dict(sorted(by_type.items())),
			"by_twin_level": dict(sorted(by_level.items())),
			"by_rule": _count_rules(findings),
		},
		"findings": findings,
	}


def _count_rules(findings: list[dict]) -> dict:
	counts: dict[str, int] = {}
	for f in findings:
		counts[f["rule"]] = counts.get(f["rule"], 0) + 1
	return dict(sorted(counts.items()))
