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

"""Which Maximo object structure each kernel reference type resolves to.

Every lookup is an `oslc.where` filter against one object structure (`mxapiasset`,
`mxapiitem`, ...). Maximo has no numeric record id in the URL the way Fiix does: the External
ID is matched against the structure's key fields — `assetnum` for assets, `itemnum` for
items, `location` for operating locations — in order, and must match exactly one record.

Object structure names are the `MXAPI*` structures IBM publishes in the Maximo Manage REST
API documentation and the mobile-app object-structure table. A site's own structures can be
added through Maximo Entity Mapping rows.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class EntitySpec:
	"""What one kernel reference type resolves to in Maximo."""

	os_name: str  # object structure name, for example "mxapiasset"
	key_fields: tuple = field(default_factory=tuple)  # oslc.where fields tried in order
	label_fields: tuple = field(default_factory=tuple)  # attributes shown for the record


# Defaults use only the correspondences that are defensible without knowing the tenant: an
# ASSET is physical equipment, an ITEM is the item master, and an OPERATING LOCATION is a
# node in Maximo's location hierarchy. Maximo's WORKORDER is a *maintenance* order, not a
# production work order, so Work Order and everything else is left for the site to map.
DEFAULT_ENTITIES: dict[str, EntitySpec] = {
	"Asset": EntitySpec(
		os_name="mxapiasset", key_fields=("assetnum",), label_fields=("description", "assetnum")
	),
	"Item": EntitySpec(os_name="mxapiitem", key_fields=("itemnum",), label_fields=("description", "itemnum")),
	"Location": EntitySpec(
		os_name="mxapioperloc", key_fields=("location",), label_fields=("description", "location")
	),
}


def spec_from_override(row: dict) -> EntitySpec:
	"""Build a spec from a Maximo Entity Mapping row: `object_structure` is the OSLC name and
	`key_fields`/`label_field` are comma-separated attribute lists."""
	os_name = (row.get("object_structure") or "").strip()
	if not os_name:
		raise ValueError("the Maximo object structure is required")
	key_fields = tuple(f.strip() for f in (row.get("key_fields") or "").split(",") if f.strip())
	label_fields = tuple(f.strip() for f in (row.get("label_fields") or "").split(",") if f.strip())
	return EntitySpec(os_name=os_name, key_fields=key_fields, label_fields=label_fields)


# Attribute names a Maximo record may use for its display text or identity, in order. The MXAPI
# structures keep their MBO column names (lowercase); `description` and the structure's key
# attribute are the common labels.
LABEL_KEYS = (
	"description",
	"assetnum",
	"itemnum",
	"location",
	"personid",
	"wonum",
	"ticketid",
	"ponum",
	"name",
	"strName",
)
# Business keys first: a followed record carries its resource `href` too, and the id shown
# for a reference is the key that was looked up, not the URL.
ID_KEYS = ("assetnum", "itemnum", "location", "personid", "wonum", "ticketid", "ponum", "id", "href")


def _dig(data: dict, keys) -> str | None:
	for key in keys:
		value = data.get(key)
		if value not in (None, ""):
			return str(value)
	return None


def record_id(record: dict | None) -> str | None:
	return _dig(record, ID_KEYS) if record else None


def record_label(record: dict | None, label_fields=(), fallback: str = "") -> str:
	"""The text shown for the record: the configured label attributes first, then the common
	name fields, then the id, then the caller's fallback."""
	if record:
		for key in tuple(label_fields) + LABEL_KEYS:
			value = record.get(key)
			if value not in (None, ""):
				return str(value)
		value = record_id(record)
		if value:
			return value
	return fallback
