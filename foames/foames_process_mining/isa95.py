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

"""ISA-95 object types for exported event logs.

Extractors name the objects an event touches in FoaMES terms: machine, lot, work_order, item,
operator. `to_isa95` renames those object types to the ISA-95 Part 2 (IEC 62264-2) object
models, so an OCEL or XES export reads in the same vocabulary as a B2MML exchange and an
object-centric analysis can group events by equipment, material lot or operations request.

Object types the table does not know pass through unchanged, and a caller can extend the table.
The clause numbers follow ISA-95.00.02-2018 and IEC 62264-2 Ed.3, which share their numbering.
"""

from __future__ import annotations

from foames.foames_process_mining.eventlog import Event, EventLog

VOCABULARIES = ("foames", "isa95")

# ISA-95 object model -> (clause, FoaMES object type names that map onto it).
ISA95_OBJECT_MODELS: dict[str, tuple[str, tuple[str, ...]]] = {
	"Person": ("5.4", ("person", "personnel", "operator", "employee", "user")),
	"Equipment": (
		"5.5",
		("equipment", "machine", "workstation", "work_center", "work_unit", "line", "unit", "cell"),
	),
	"PhysicalAsset": ("5.6", ("physical_asset", "asset", "facility_asset")),
	"MaterialDefinition": ("5.7", ("material_definition", "material", "item", "product")),
	"MaterialLot": ("5.7", ("material_lot", "lot", "batch", "serial_no", "serial")),
	"MaterialSubLot": ("5.7", ("material_sublot", "sublot")),
	"ProcessSegment": ("5.8", ("process_segment", "operation", "routing_step")),
	"OperationsDefinition": ("6.1", ("operations_definition", "recipe", "routing", "bom")),
	"OperationsSchedule": ("6.2", ("operations_schedule", "production_schedule", "schedule")),
	"OperationsRequest": ("6.2.3", ("operations_request", "work_order", "job_order", "production_order")),
	"SegmentRequirement": ("6.2.4", ("segment_requirement", "job_card")),
	"OperationsResponse": ("6.3", ("operations_response", "production_report")),
}

OBJECT_TYPE_MAP: dict[str, str] = {
	alias: model for model, (_clause, aliases) in ISA95_OBJECT_MODELS.items() for alias in aliases
}


def isa95_object_type(object_type: str, extra: dict[str, str] | None = None) -> str:
	"""The ISA-95 object model name for a FoaMES object type; unknown types come back as given."""
	key = _key(object_type)
	extensions = {_key(k): str(v) for k, v in (extra or {}).items()}
	if key in extensions:
		return extensions[key]
	return OBJECT_TYPE_MAP.get(key, object_type)


def to_isa95(log: EventLog, extra: dict[str, str] | None = None) -> EventLog:
	"""A copy of the log with every event's object types renamed to ISA-95 object models.

	When two FoaMES types land on the same model (machine and unit both become Equipment), their
	ids merge in first-seen order without duplicates. Case ids, activities and attributes stay as
	they are.
	"""
	extensions = {_key(k): str(v) for k, v in (extra or {}).items()}
	events: list[Event] = []
	for event in log:
		objects: dict[str, list[str]] = {}
		seen: dict[str, set[str]] = {}
		for object_type, ids in event.objects.items():
			model = isa95_object_type(object_type, extensions)
			merged = objects.setdefault(model, [])
			known = seen.setdefault(model, set())
			for object_id in ids:
				if object_id not in known:
					known.add(object_id)
					merged.append(object_id)
		events.append(
			Event(
				event.case_id,
				event.activity,
				event.timestamp,
				event.resource,
				event.lifecycle,
				dict(event.attributes),
				objects,
			)
		)
	return EventLog(events, name=log.name, attributes={**log.attributes, "foames:object_vocabulary": "isa95"})


def object_model_table() -> list[dict]:
	"""The mapping as rows (model, clause, foames object types), for docs and API callers."""
	return [
		{"model": model, "clause": clause, "foames": list(aliases)}
		for model, (clause, aliases) in ISA95_OBJECT_MODELS.items()
	]


def _key(object_type) -> str:
	return str(object_type).strip().lower().replace(" ", "_").replace("-", "_")
