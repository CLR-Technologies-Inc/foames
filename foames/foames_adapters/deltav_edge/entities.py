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

"""Which DeltaV Edge graph entities each kernel reference type resolves to.

Every lookup goes through the same graph endpoint: an External Reference's `external_id` is
either a numeric entity id (`graph/{id}`) or a path (`graph?path={system}/{path}`; the system
name from DeltaV Edge Settings is prepended when missing). A mapping row can restrict the
entity kinds that count as a match — the Edge graph holds control modules, function blocks,
parameters, areas, equipment and unit modules, batch operations, phases and steps, and not
every one of them is the same thing as a FoaMES reference.

The defaults map only where the correspondence is defensible; a site overrides or extends them
in DeltaV Edge Settings. Entity kinds are compared without case, spaces, hyphens or
underscores, so "Control Module" matches `controlmodule` however the graph spells it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class EntitySpec:
	"""What one kernel reference type resolves to on the Edge graph."""

	kinds: tuple[str, ...] = ()  # acceptable DeltaV entity kinds; empty accepts any
	label_field: str = "name"  # property shown for the record; falls back to its id/path

	def accepts(self, kind: str | None) -> bool:
		if not self.kinds:
			return True
		if not kind:
			return False
		normalized = normalize_kind(kind)
		return any(normalize_kind(k) == normalized for k in self.kinds)


def normalize_kind(kind: str) -> str:
	return re.sub(r"[^a-z0-9]", "", (kind or "").lower())


# The entity kinds Emerson's developer guide lists for the graph. Defaults use only the
# correspondences that are defensible without knowing the site: an Asset is physical equipment
# (Equipment Module or Unit Module), a Location is an Area or Process Cell grouping, and a
# Workstation is the Control Module that runs the equipment. Everything else — including
# DeltaV's batch "Operation", which is a procedural step, not a routing operation — is left
# for the site to map deliberately.
DEFAULT_ENTITIES: dict[str, EntitySpec] = {
	"Asset": EntitySpec(kinds=("Equipment Module", "Unit Module")),
	"Location": EntitySpec(kinds=("Area", "Process Cell")),
	"Workstation": EntitySpec(kinds=("Control Module",)),
}


def spec_from_override(row: dict) -> EntitySpec:
	"""Build a spec from a DeltaV Edge Entity Mapping row: `entity_kinds` is a comma-separated
	list of acceptable kinds (empty accepts any) and `label_field` names the property shown."""
	kinds = tuple(k.strip() for k in (row.get("entity_kinds") or "").split(",") if k.strip())
	return EntitySpec(kinds=kinds, label_field=(row.get("label_field") or "name").strip() or "name")


# Property names the graph answer may use for the entity's kind and display text. The published
# guide does not fix the JSON field names, so the common spellings are tried in order.
KIND_KEYS = ("type", "entityType", "entity_type", "kind", "category", "nodeType", "objectType")
LABEL_KEYS = ("name", "Name", "displayName", "display_name", "label", "text")
ID_KEYS = ("id", "entityId", "entity_id", "nodeId")
PATH_KEYS = ("path", "Path")


def _dig(data, keys) -> str | None:
	if not isinstance(data, dict):
		return None
	for key in keys:
		value = data.get(key)
		if value not in (None, ""):
			return str(value)
	return None


def entity_record(data):
	"""The entity object inside a graph answer: the dict itself, its first list item, or the
	first nested dict that looks like an entity (has a kind or a label)."""
	if data is None:
		return None
	if isinstance(data, list):
		for item in data:
			record = entity_record(item)
			if record is not None:
				return record
		return None
	if not isinstance(data, dict):
		return None
	if _dig(data, KIND_KEYS) or _dig(data, LABEL_KEYS) or _dig(data, ID_KEYS):
		return data
	for value in data.values():
		if isinstance(value, (dict, list)):
			record = entity_record(value)
			if record is not None:
				return record
	return None


def entity_kind(record: dict | None) -> str | None:
	return _dig(record, KIND_KEYS) if record else None


def entity_id(record: dict | None) -> str | None:
	return _dig(record, ID_KEYS) if record else None


def entity_path(record: dict | None) -> str | None:
	return _dig(record, PATH_KEYS) if record else None


def entity_label(record: dict | None, label_field: str = "name", fallback: str = "") -> str:
	"""The text shown for the record: the configured label property first, then the common
	spellings, then the entity id or path, then the caller's fallback."""
	if record:
		if label_field and label_field != "name":
			value = record.get(label_field)
			if value not in (None, ""):
				return str(value)
		value = _dig(record, LABEL_KEYS)
		if value:
			return value
		value = entity_id(record) or entity_path(record)
		if value:
			return value
	return fallback
