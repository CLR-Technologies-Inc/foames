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

"""OCEL 2.0 (object-centric event log) JSON export and import.

A manufacturing event rarely has one case: a count on a press belongs to the machine, the order
being run and the lot it fills. OCEL keeps every object an event touched, so the same log can be
flattened on any of them. The JSON here follows the OCEL 2.0 standard (ocel-standard.org):
objectTypes, eventTypes, objects, events, with events holding relationships to objects.
"""

from __future__ import annotations

import json

from foames.foames_process_mining.eventlog import COMPLETE, Event, EventLog, parse_timestamp

CASE_OBJECT_TYPE = "case"
RAW_ID_ATTRIBUTE = "foames:raw_id"
STATIC_TIME = "1970-01-01T00:00:00Z"  # OCEL 2.0 convention for attributes that never change


def to_ocel(log: EventLog, case_object_type: str = CASE_OBJECT_TYPE) -> dict:
	"""The log as an OCEL 2.0 dict. The case id becomes an object of `case_object_type` so a log
	with no explicit objects is still a valid object-centric log."""
	object_types: dict[str, dict] = {}
	event_types: dict[str, dict] = {}
	objects: dict[tuple[str, str], dict] = {}
	taken: dict[str, tuple[str, str]] = {}  # OCEL object id -> (type, raw id); ids span types
	assigned: dict[tuple[str, str], str] = {}
	events = []

	def unique_id(object_type: str, raw_id: str) -> str:
		# The first object to use an id keeps it; a later object with the same id is qualified
		# with its type (and a counter if that is taken too), so a work order that is both the
		# case and a work_order object stays two distinct objects with two distinct ids.
		key = (object_type, raw_id)
		if key in assigned:
			return assigned[key]
		candidate, n = raw_id, 1
		while taken.setdefault(candidate, key) != key:
			n += 1
			candidate = f"{object_type}:{raw_id}" if n == 2 else f"{object_type}:{raw_id}:{n - 1}"
		assigned[key] = candidate
		return candidate

	for index, event in enumerate(log, start=1):
		touched = {case_object_type: [event.case_id]}
		for object_type, ids in event.objects.items():
			touched.setdefault(object_type, []).extend(ids)
		relationships = []
		for object_type, ids in touched.items():
			type_entry = object_types.setdefault(object_type, {"name": object_type, "attributes": []})
			for raw_id in dict.fromkeys(ids):
				oid = unique_id(object_type, raw_id)
				if (object_type, raw_id) not in objects:
					objects[(object_type, raw_id)] = _object(type_entry, oid, raw_id)
				relationships.append({"objectId": oid, "qualifier": object_type})
		activity_type = event_types.setdefault(event.activity, {"name": event.activity, "attributes": []})
		attributes: list[dict[str, object]] = [{"name": "lifecycle", "value": event.lifecycle or COMPLETE}]
		if event.resource:
			attributes.append({"name": "resource", "value": event.resource})
		for key, value in event.attributes.items():
			attributes.append(
				{"name": str(key), "value": value if isinstance(value, int | float | bool) else str(value)}
			)
		_register_attributes(activity_type, attributes)
		events.append(
			{
				"id": f"e{index}",
				"type": event.activity,
				"time": event.timestamp.isoformat(),
				"attributes": attributes,
				"relationships": relationships,
			}
		)

	_register_attributes(event_types.setdefault("__all__", {"name": "__all__", "attributes": []}), [])
	event_types.pop("__all__")
	return {
		"objectTypes": list(object_types.values()),
		"eventTypes": list(event_types.values()),
		"objects": list(objects.values()),
		"events": events,
	}


def to_ocel_json(log: EventLog, **kwargs) -> str:
	return json.dumps(to_ocel(log, **kwargs), indent=1, default=str)


def from_ocel(data: dict | str | bytes, case_object_type: str = CASE_OBJECT_TYPE, name: str = "") -> EventLog:
	"""Flatten an OCEL 2.0 log on `case_object_type`. An event related to several objects of
	that type appears once per object, which is the standard flattening."""
	document: dict = json.loads(data) if isinstance(data, str | bytes) else data
	type_of = {obj["id"]: obj["type"] for obj in document.get("objects", [])}
	raw_of = {
		obj["id"]: str(a["value"])
		for obj in document.get("objects", [])
		for a in obj.get("attributes", [])
		if a.get("name") == RAW_ID_ATTRIBUTE
	}
	events: list[Event] = []
	for raw in document.get("events", []):
		attributes = {a["name"]: a["value"] for a in raw.get("attributes", [])}
		lifecycle = attributes.pop("lifecycle", COMPLETE)
		resource = attributes.pop("resource", None)
		objects: dict[str, list[str]] = {}
		for rel in raw.get("relationships", []):
			object_type = type_of.get(rel["objectId"], rel.get("qualifier", "object"))
			objects.setdefault(object_type, []).append(
				raw_of[rel["objectId"]]
				if rel["objectId"] in raw_of
				else _raw_id(rel["objectId"], object_type, type_of)
			)
		cases = objects.pop(case_object_type, None) or [raw["id"]]
		for case_id in cases:
			events.append(
				Event(
					case_id,
					raw["type"],
					parse_timestamp(raw["time"]),
					resource,
					lifecycle,
					dict(attributes),
					objects,
				)
			)
	return EventLog(events, name=name)


def _object(type_entry: dict, oid: str, raw_id: str) -> dict:
	"""An OCEL object. A qualified id records the FoaMES id it stands for, so import restores it."""
	if oid == raw_id:
		return {"id": oid, "type": type_entry["name"], "attributes": []}
	if not any(a["name"] == RAW_ID_ATTRIBUTE for a in type_entry["attributes"]):
		type_entry["attributes"].append({"name": RAW_ID_ATTRIBUTE, "type": "string"})
	return {
		"id": oid,
		"type": type_entry["name"],
		"attributes": [{"name": RAW_ID_ATTRIBUTE, "time": STATIC_TIME, "value": raw_id}],
	}


def _raw_id(object_id: str, object_type: str, type_of: dict[str, str]) -> str:
	"""Undo the qualification of a log written without the raw-id attribute. Such an exporter
	qualified an id only when its raw form already belonged to another type, so the prefix is
	dropped only in that case; an id whose own text starts with its type name stays as it is."""
	prefix = f"{object_type}:"
	if object_id.startswith(prefix):
		raw = object_id[len(prefix) :]
		if type_of.get(raw, object_type) != object_type:
			return raw
	return object_id


def _register_attributes(event_type: dict, attributes: list[dict]):
	known = {a["name"] for a in event_type["attributes"]}
	for attribute in attributes:
		if attribute["name"] not in known:
			value = attribute["value"]
			kind = (
				"boolean"
				if isinstance(value, bool)
				else "integer"
				if isinstance(value, int)
				else "float"
				if isinstance(value, float)
				else "string"
			)
			event_type["attributes"].append({"name": attribute["name"], "type": kind})
			known.add(attribute["name"])
