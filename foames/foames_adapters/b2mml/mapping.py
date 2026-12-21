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


"""Plain-Python conversion between FoaMES records (as dicts) and the ISA-95 objects in isa95.

The site API reads records with the caller's permissions and passes them here as dicts; on import it
writes what these functions return. Keeping the field mapping here lets it be tested without a site
and read in one place. Rates, costs and free-text notes stay out of every export.
"""

from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, tzinfo

from foames.foames_adapters.b2mml.isa95 import (
	WORK_CENTER_LEVELS,
	WORK_UNIT_LEVELS,
	Equipment,
	EquipmentClass,
	Isa95Document,
	MaterialClass,
	MaterialDefinition,
	MaterialLot,
	OperationsRequest,
	OperationsSchedule,
	Person,
	PersonnelClass,
	ProcessSegment,
	Property,
	Quantity,
	ResourceSpec,
	SegmentRequirement,
)

# Machine fields exchanged as equipment properties: (fieldname, property id, unit).
MACHINE_PROPERTIES = (
	("manufacturer", "Manufacturer", ""),
	("model_number", "ModelNumber", ""),
	("serial_number", "SerialNumber", ""),
	("firmware_version", "FirmwareVersion", ""),
	("source_id", "SourceID", ""),
	("ecl", "EquipmentComplexityLevel", ""),
	("ideal_cycle_seconds", "IdealCycleTime", "s"),
)
MACHINE_LEVEL = "WorkCell"
LINE_LEVEL = "ProductionLine"

# Material Handling Profile fields exchanged as material class properties.
PROFILE_PROPERTIES = (
	("mpc_level", "MaterialProcessingComplexity", ""),
	("hazard_rating", "HazardRating", ""),
	("exposure_band", "ExposureBand", ""),
	("moisture_sensitivity", "MoistureSensitivityLevel", ""),
	("storage_temperature", "StorageTemperature", ""),
	("atmosphere", "Atmosphere", ""),
	("cleanliness", "Cleanliness", ""),
	("esd_sensitivity", "ESDSensitivity", ""),
	("physical_form", "PhysicalForm", ""),
	("shortest_time_limit_hours", "ShortestTimeLimit", "h"),
)

# Cycle Time Standard fields exchanged as process segment parameters.
STANDARD_PARAMETERS = (
	("cycle_seconds", "CycleTime", "s"),
	("setup_seconds", "SetupTime", "s"),
	("parts_per_cycle", "PartsPerCycle", ""),
	("automatic_seconds", "AutomaticTime", "s"),
	("manual_seconds", "ManualTime", "s"),
	("allowance_percent", "Allowance", "%"),
)
OPERATOR_CLASS = "FoaMES Operator"
OPEN_QUEUE_STATUSES = ("Waiting", "In Process", "On Hold")


def iso(value, zone: tzinfo | None = None) -> str:
	"""A site datetime (naive, site-local) as ISO 8601 with the site's offset; "" when empty."""
	if value in (None, ""):
		return ""
	if isinstance(value, str):
		value = datetime.fromisoformat(value.replace(" ", "T"))
	if value.tzinfo is None and zone is not None:
		value = value.replace(tzinfo=zone)
	return value.isoformat()


def site_datetime(text: str, zone: tzinfo | None = None) -> datetime | None:
	"""An ISO 8601 date-time from a document as a naive site-local datetime, which Frappe stores."""
	text = (text or "").strip()
	if not text:
		return None
	if text.endswith(("Z", "z")):
		text = text[:-1] + "+00:00"
	try:
		value = datetime.fromisoformat(text)
	except ValueError as error:
		raise ValueError(f"{text!r} is not an ISO 8601 date-time") from error
	if value.tzinfo is not None:
		value = (
			value.astimezone(zone).replace(tzinfo=None) if zone is not None else value.replace(tzinfo=None)
		)
	return value


def _props(row: dict, fields) -> list[Property]:
	out = []
	for fieldname, prop_id, uom in fields:
		value = row.get(fieldname)
		if value in (None, "", 0, 0.0) and fieldname not in ("ecl",):
			continue
		if value in (None, ""):
			continue
		data_type = "double" if isinstance(value, int | float) and not isinstance(value, bool) else "string"
		out.append(Property(id=prop_id, value=_plain(value), uom=uom, data_type=data_type))
	return out


def _plain(value) -> str:
	if isinstance(value, float) and value.is_integer():
		return str(int(value))
	return str(value)


# ---------------------------------------------------------------------------------------------- export


def equipment_from_machines(machines: list[dict], asset_ids: dict[str, str] | None = None) -> Isa95Document:
	"""Machines grouped under their line: each line is ProductionLine equipment, each machine a
	WorkCell child. A machine with no line is top-level. Machine types become equipment classes."""
	asset_ids = asset_ids or {}
	lines: OrderedDict[str, Equipment] = OrderedDict()
	top: list[Equipment] = []
	classes: OrderedDict[str, EquipmentClass] = OrderedDict()
	for row in sorted(machines, key=lambda r: (r.get("line") or "", r["name"])):
		machine_type = (row.get("machine_type") or "").strip()
		if machine_type:
			classes.setdefault(machine_type, EquipmentClass(id=machine_type, level=MACHINE_LEVEL))
		equipment = Equipment(
			id=row["name"],
			description=row.get("title") or "",
			level=MACHINE_LEVEL,
			class_ids=[machine_type] if machine_type else [],
			physical_asset_id=asset_ids.get(row.get("asset_reference") or "", ""),
			properties=_props(row, MACHINE_PROPERTIES),
		)
		line = (row.get("line") or "").strip()
		if line:
			lines.setdefault(line, Equipment(id=line, level=LINE_LEVEL)).children.append(equipment)
		else:
			top.append(equipment)
	return Isa95Document(equipment=[*lines.values(), *top], equipment_classes=list(classes.values()))


def material_from_site(
	profiles: list[dict], items: list[dict], queue_entries: list[dict], bins: list[dict]
) -> Isa95Document:
	"""Material handling profiles as material classes; ERP items (External References of type
	Item, plus items named on profiles, queue entries and lineside bins) as material definitions;
	open queue entries with a batch as material lots, summed per item and batch."""
	classes = [
		MaterialClass(
			id=p["name"], description=p.get("title") or "", properties=_props(p, PROFILE_PROPERTIES)
		)
		for p in profiles
	]
	class_ids_by_item: dict[str, list[str]] = {}
	for p in profiles:
		if p.get("item"):
			class_ids_by_item.setdefault(p["item"], []).append(p["name"])
	definitions: OrderedDict[str, MaterialDefinition] = OrderedDict()
	for row in items:
		definitions.setdefault(
			row["external_id"], MaterialDefinition(id=row["external_id"], description=row.get("label") or "")
		)
	for source in (profiles, queue_entries, bins):
		for row in source:
			item = (row.get("item") or "").strip()
			if item:
				definitions.setdefault(item, MaterialDefinition(id=item))
	for item, definition in definitions.items():
		definition.class_ids = class_ids_by_item.get(item, [])
	lots: OrderedDict[tuple[str, str], MaterialLot] = OrderedDict()
	for row in queue_entries:
		batch = (row.get("batch") or "").strip()
		if not batch or row.get("status") not in OPEN_QUEUE_STATUSES:
			continue
		key = (row.get("item") or "", batch)
		uom = row.get("uom") or ""
		lot = lots.get(key)
		if lot is None:
			lot = MaterialLot(
				id=batch,
				definition_id=row.get("item") or "",
				status=row.get("status") or "",
				quantity=Quantity(0.0, uom),
				properties=[Property(id="StorageLocation", value=row.get("queue") or "")]
				if row.get("queue")
				else [],
			)
			lots[key] = lot
		# Quantities add up per unit only: 1 kg and 500 g stay two Quantity elements of the lot.
		quantity = _quantity_in(lot, uom)
		quantity.value = float(quantity.value) + float(row.get("quantity") or 0)
	return Isa95Document(
		material_classes=classes,
		material_definitions=list(definitions.values()),
		material_lots=list(lots.values()),
	)


def _quantity_in(lot: MaterialLot, uom: str) -> Quantity:
	"""The lot's quantity in `uom`, added as a further quantity when the lot has another unit."""
	for quantity in (lot.quantity, *lot.other_quantities):
		if quantity is not None and quantity.uom == uom:
			return quantity
	quantity = Quantity(0.0, uom)
	lot.other_quantities.append(quantity)
	return quantity


def personnel_from_site(roles: list[str], users: list[dict]) -> Isa95Document:
	"""Roles as personnel classes and users as persons. `users` rows: name, full_name, roles."""
	role_set = set(roles)
	return Isa95Document(
		personnel_classes=[PersonnelClass(id=role) for role in roles],
		persons=[
			Person(
				id=u["name"],
				description=u.get("full_name") or "",
				class_ids=[r for r in u.get("roles") or [] if r in role_set],
			)
			for u in users
		],
	)


def process_segments_from_standards(
	standards: list[dict], item_ids: dict[str, str] | None = None
) -> Isa95Document:
	"""Cycle Time Standards as process segments: the machine as equipment specification, an
	operator when the cycle has manual time, and the item as produced material."""
	item_ids = item_ids or {}
	segments = []
	for row in standards:
		specs = []
		if float(row.get("manual_seconds") or 0) > 0:
			per_operator = float(row.get("machines_per_operator") or 0)
			specs.append(
				ResourceSpec(
					kind="personnel",
					id="Operator",
					class_ids=[OPERATOR_CLASS],
					quantity=Quantity(round(1 / per_operator, 4), "person") if per_operator > 0 else None,
				)
			)
		if row.get("machine"):
			specs.append(
				ResourceSpec(
					kind="equipment", id="Machine", object_ids=[row["machine"]], quantity=Quantity(1.0)
				)
			)
		item = item_ids.get(row.get("item_reference") or "", "")
		if item:
			specs.append(
				ResourceSpec(
					kind="material",
					id="Output",
					object_ids=[item],
					use="Produced",
					quantity=Quantity(float(row.get("parts_per_cycle") or 1)),
				)
			)
		segments.append(
			ProcessSegment(
				id=row["name"],
				description=row.get("title") or "",
				parameters=_props(row, STANDARD_PARAMETERS),
				specs=specs,
			)
		)
	return Isa95Document(process_segments=segments)


def _planned_minutes(row: dict, op: dict | None) -> float:
	"""Setup plus run minutes: as placed by Build when the row has a placement, else the row's own
	run minutes or quantity times cycle seconds."""
	if op and (op.get("setup_minutes") or op.get("run_minutes")):
		return float(op.get("setup_minutes") or 0) + float(op.get("run_minutes") or 0)
	run = float(row.get("run_minutes") or 0)
	if not run and row.get("cycle_seconds"):
		run = float(row.get("quantity") or 0) * float(row["cycle_seconds"]) / 60.0
	return float(row.get("setup_minutes") or 0) + run


def schedule_from_site(
	schedule: dict, jobs: list[dict], scheduled: list[dict], zone: tzinfo | None = None
) -> Isa95Document:
	"""A Production Schedule as an operations schedule: one operations request per job (the ERP work
	order), one segment requirement per row (the operation). A row that has been scheduled carries
	its machine and its planned start and end; otherwise its release and due dates."""
	placed: dict[tuple[str, str, int], dict] = {}
	for placement in scheduled:
		placed[
			(
				placement.get("job") or "",
				placement.get("operation") or "",
				int(placement.get("sequence") or 0),
			)
		] = placement
	requests: OrderedDict[str, OperationsRequest] = OrderedDict()
	for row in sorted(
		jobs, key=lambda r: (r.get("job") or "", int(r.get("sequence") or 0), int(r.get("idx") or 0))
	):
		job = row.get("job") or ""
		request: OperationsRequest | None = requests.get(job)
		if request is None:
			request = OperationsRequest(
				id=job, priority=int(row["priority"]) if row.get("priority") else None
			)
			requests[job] = request
		op: dict | None = placed.get((job, row.get("operation") or "", int(row.get("sequence") or 0)))
		if op and not op.get("start_time"):
			# Build records an operation it could not place as Unscheduled, without times or a
			# machine: the row's own constraints still apply.
			state = op.get("status") or ""
			op = None
		else:
			state = (op.get("status") or "") if op else ""
		equipment_ids = [op["machine"]] if op and op.get("machine") else _split(row.get("machines"))
		requirements = []
		if equipment_ids or row.get("machine_type"):
			requirements.append(
				ResourceSpec(
					kind="equipment",
					object_ids=equipment_ids,
					class_ids=[row["machine_type"]] if row.get("machine_type") else [],
				)
			)
		minutes = _planned_minutes(row, op)
		parameters = []
		if row.get("quantity"):
			parameters.append(
				Property(id="Quantity", value=_plain(float(row["quantity"])), data_type="double")
			)
		if row.get("setup_group"):
			parameters.append(Property(id="SetupGroup", value=row["setup_group"]))
		operation = row.get("operation") or ""
		segment = SegmentRequirement(
			id=f"{job}/{int(row.get('sequence') or 0)}" + (f"/{operation}" if operation else ""),
			description=operation,
			process_segment_id=operation,
			earliest_start=iso(op.get("start_time") if op else row.get("release_date"), zone),
			latest_end=iso(op.get("end_time") if op else row.get("due_date"), zone),
			duration_seconds=minutes * 60 if minutes else None,
			state=state,
			parameters=parameters,
			requirements=requirements,
		)
		request.segments.append(segment)
		due = iso(row.get("due_date"), zone)
		release = iso(row.get("release_date"), zone)
		if due and (not request.end or due > request.end):
			request.end = due
		if release and (not request.start or release < request.start):
			request.start = release
	return Isa95Document(
		schedules=[
			OperationsSchedule(
				id=schedule["name"],
				description=schedule.get("title") or "",
				start=iso(schedule.get("schedule_start"), zone),
				published=iso(schedule.get("published_on"), zone),
				requests=list(requests.values()),
			)
		]
	)


def _split(text) -> list[str]:
	return [part.strip() for part in (text or "").replace("\n", ",").split(",") if part.strip()]


# ---------------------------------------------------------------------------------------------- import


def machines_from_equipment(doc: Isa95Document) -> tuple[list[dict], list[str]]:
	"""Machine field dicts for the work-unit equipment of a document, and warnings.

	Equipment at a work unit level (WorkUnit, Unit, WorkCell, StorageUnit), or leaf equipment with no
	level, becomes a Machine whose code is the equipment ID; the nearest ancestor at a work center
	level gives its line; the first equipment class its machine type; known properties fill the
	nameplate fields."""
	by_prop = {prop_id: fieldname for fieldname, prop_id, _uom in MACHINE_PROPERTIES}
	by_prop.update({fieldname: fieldname for fieldname, _prop_id, _uom in MACHINE_PROPERTIES})
	parents: dict[int, Equipment | None] = {}
	machines, warnings = [], []
	for top in doc.equipment:
		for equipment, parent in top.walk():
			parents[id(equipment)] = parent
			is_unit = equipment.level in WORK_UNIT_LEVELS or (not equipment.level and not equipment.children)
			if not is_unit:
				if equipment.level and equipment.level not in WORK_CENTER_LEVELS and not equipment.children:
					warnings.append(f"{equipment.id}: level {equipment.level} is not imported as a machine")
				continue
			line = ""
			ancestor = parent
			while ancestor is not None:
				if ancestor.level in WORK_CENTER_LEVELS or not ancestor.level:
					line = ancestor.id
					break
				ancestor = parents.get(id(ancestor))
			fields = {"code": equipment.id, "title": equipment.description or equipment.id, "line": line}
			if equipment.class_ids:
				fields["machine_type"] = equipment.class_ids[0]
			for prop in equipment.properties:
				fieldname = by_prop.get(prop.id)
				if not fieldname or prop.value in (None, ""):
					continue
				if fieldname == "ideal_cycle_seconds":
					try:
						fields[fieldname] = float(prop.value)
					except ValueError:
						warnings.append(f"{equipment.id}: {prop.id} {prop.value!r} is not a number")
				elif fieldname == "ecl":
					if str(prop.value) in {"1", "2", "3", "4", "5"}:
						fields[fieldname] = str(prop.value)
					else:
						warnings.append(f"{equipment.id}: {prop.id} must be 1 to 5")
				else:
					fields[fieldname] = str(prop.value)[:140]
			machines.append(fields)
	return machines, warnings


def schedule_rows_from(
	doc: Isa95Document, known_machines: set[str], zone: tzinfo | None = None
) -> tuple[list[dict], list[str]]:
	"""Production Schedule Job rows for every segment requirement of the document, and warnings.

	The request ID is the job, the process segment ID (else the segment ID) the operation, the
	segment's position the sequence, its earliest start and latest end the release and due dates
	(the request's own times when the segment has none), its duration the run minutes, and its
	equipment requirement the machines and machine type. Machines the site does not know are left
	out with a warning. A segment whose named machines are all unknown is held back with a warning,
	so a requirement for specific equipment never widens to a whole class or to every machine."""
	rows, warnings = [], []
	for schedule in doc.schedules:
		for request in schedule.requests:
			for position, segment in enumerate(request.segments, start=1):
				machines, machine_type, named = [], "", []
				for spec in segment.requirements:
					if spec.kind != "equipment":
						continue
					named.extend(spec.object_ids)
					for machine in spec.object_ids:
						if machine in known_machines:
							machines.append(machine)
						else:
							warnings.append(
								f"{request.id} / {segment.id}: unknown machine {machine} left out"
							)
					if spec.class_ids and not machine_type:
						machine_type = spec.class_ids[0]
				if named and not machines:
					warnings.append(
						f"{request.id} / {segment.id}: not imported, none of its machines "
						f"({', '.join(named)}) exist on this site"
					)
					continue
				quantity = None
				setup_group = ""
				for prop in segment.parameters:
					if prop.id.lower() == "setupgroup":
						setup_group = (prop.value or "").strip()[:140]
					if prop.id.lower() == "quantity":
						try:
							quantity = float(prop.value)
						except ValueError:
							warnings.append(
								f"{request.id} / {segment.id}: quantity {prop.value!r} is not a number"
							)
				if quantity is None:
					for spec in segment.requirements:
						if spec.kind == "material" and spec.use == "Produced" and spec.quantity:
							try:
								quantity = float(spec.quantity.value)
							except (TypeError, ValueError):
								quantity = None
							break
				try:
					release = site_datetime(segment.earliest_start or request.start, zone)
					due = site_datetime(segment.latest_end or request.end, zone)
				except ValueError as error:
					warnings.append(f"{request.id} / {segment.id}: {error}")
					release = due = None
				row = {
					"job": request.id[:140],
					"operation": (segment.process_segment_id or segment.description or segment.id)[:140],
					"sequence": position * 10,
					"quantity": quantity or 0,
					"priority": request.priority or 0,
					"machines": "\n".join(machines),
					"machine_type": machine_type,
					"release_date": release,
					"due_date": due,
					"source": "B2MML",
				}
				if setup_group:
					row["setup_group"] = setup_group
				if segment.duration_seconds:
					row["run_minutes"] = round(segment.duration_seconds / 60, 3)
				rows.append(row)
	return rows, warnings
