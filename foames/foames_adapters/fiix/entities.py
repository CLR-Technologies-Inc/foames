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

"""Which Fiix object class each kernel reference type resolves to.

Every lookup is a `FindByIdRequest` or a `FindRequest` against one class name (`Asset`,
`WorkOrder`, `User`, ...). Fiix's External ID is the object's numeric `id`; a non-numeric id is
looked up by `strCode` and then `strName` and must match exactly one record.

Fiix has no separate Location object: sites, facilities, locations and equipment are all `Asset`
records in one hierarchy (`intKind` tells them apart, `intAssetLocationID`/`intAssetParentID`
link them). Because resolution is by id, mapping Location to `Asset` is still exact — the id
names the record. The defaults map only the two correspondences that are defensible without
knowing the tenant; a Fiix work order is a *maintenance* order, not a production work order, so
Work Order and everything else is left for the site to map deliberately.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EntitySpec:
	"""What one kernel reference type resolves to in Fiix."""

	class_name: str  # Fiix object class, for example "Asset" or "WorkOrder"
	label_field: str = "strName"  # property shown for the record; falls back to its id


# Fiix class names come from the published API object reference (the DTO class names in
# fiix-cmms-client-java). Defaults use only the correspondences that are defensible: an Asset is
# physical equipment, and a Location is an Asset node in Fiix's asset hierarchy.
DEFAULT_ENTITIES: dict[str, EntitySpec] = {
	"Asset": EntitySpec(class_name="Asset"),
	"Location": EntitySpec(class_name="Asset"),
}


def spec_from_override(row: dict) -> EntitySpec:
	"""Build a spec from a Fiix Entity Mapping row: `class_name` is the Fiix object class and
	`label_field` names the property shown."""
	class_name = (row.get("class_name") or "").strip()
	if not class_name:
		raise ValueError("the Fiix class name is required")
	return EntitySpec(
		class_name=class_name, label_field=(row.get("label_field") or "strName").strip() or "strName"
	)


# Property names a Fiix record may use for its display text, in order. `strName`/`strCode`/
# `strDescription` are the documented name fields; the rest are tolerated spellings.
LABEL_KEYS = ("strName", "strCode", "strDescription", "name", "Name", "description")
ID_KEYS = ("id", "ID")


def _dig(data: dict, keys) -> str | None:
	for key in keys:
		value = data.get(key)
		if value not in (None, ""):
			return str(value)
	return None


def record_id(record: dict | None) -> str | None:
	return _dig(record, ID_KEYS) if record else None


def record_label(record: dict | None, label_field: str = "strName", fallback: str = "") -> str:
	"""The text shown for the record: the configured label property first, then the common
	name fields, then the id, then the caller's fallback."""
	if record:
		if label_field and label_field != "strName":
			value = record.get(label_field)
			if value not in (None, ""):
				return str(value)
		value = _dig(record, LABEL_KEYS)
		if value:
			return value
		value = record_id(record)
		if value:
			return value
	return fallback
