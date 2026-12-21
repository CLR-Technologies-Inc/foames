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


"""A neutral ISA-95 Part 2 object model and the map from each object to FoaMES.

ANSI/ISA-95.00.02-2018 and IEC 62264-2 Ed. 3 (2026) number the resource models in the same clauses:
personnel information 5.4, role-based equipment 5.5, physical asset 5.6, material 5.7, process
segment 5.8, and in clause 6 operations definition 6.1, operations schedule 6.2 (operations request
6.2.3, segment requirement 6.2.4) and operations performance 6.3. The dataclasses below carry the
attributes FoaMES reads and writes; their names follow the standard's object names so a reader can
check them against it. Standard text is not reproduced here.

An ERP work order has no object of that name in Part 2. FoaMES exchanges it as an operations request
(6.2.3) whose operations become segment requirements (6.2.4). Part 4 (IEC 62264-4) calls the
executable unit a job order; the same request carries it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Equipment levels of the role-based equipment hierarchy (5.5 and Part 1), as B2MML spells them.
EQUIPMENT_LEVELS = (
	"Enterprise",
	"Site",
	"Area",
	"WorkCenter",
	"ProcessCell",
	"ProductionUnit",
	"ProductionLine",
	"StorageZone",
	"WorkUnit",
	"Unit",
	"WorkCell",
	"StorageUnit",
	"EquipmentModule",
	"ControlModule",
	"Other",
)
# Levels whose equipment does the work: these become FoaMES Machines on import.
WORK_UNIT_LEVELS = frozenset({"WorkUnit", "Unit", "WorkCell", "StorageUnit"})
# Levels that group work units into a line or cell: the Machine's `line` on import.
WORK_CENTER_LEVELS = frozenset(
	{"WorkCenter", "ProcessCell", "ProductionUnit", "ProductionLine", "StorageZone"}
)

OPERATIONS_TYPES = ("Production", "Maintenance", "Quality", "Inventory", "Mixed")
MATERIAL_USES = ("Consumed", "Produced", "Consumable", "Replaced Asset", "Replacement Asset", "Sample")


@dataclass
class Property:
	"""A named value with its unit: the property objects of every resource model."""

	id: str
	value: str = ""
	uom: str = ""
	data_type: str = "string"
	description: str = ""


@dataclass
class Quantity:
	value: float | str
	uom: str = ""


@dataclass
class EquipmentClass:
	id: str
	description: str = ""
	level: str = ""
	properties: list[Property] = field(default_factory=list)


@dataclass
class Equipment:
	id: str
	description: str = ""
	level: str = ""
	class_ids: list[str] = field(default_factory=list)
	physical_asset_id: str = ""
	properties: list[Property] = field(default_factory=list)
	children: list[Equipment] = field(default_factory=list)

	def walk(self, parent: Equipment | None = None):
		"""(equipment, parent) for this equipment and everything below it, depth first."""
		yield self, parent
		for child in self.children:
			yield from child.walk(self)


@dataclass
class MaterialClass:
	id: str
	description: str = ""
	properties: list[Property] = field(default_factory=list)


@dataclass
class MaterialDefinition:
	id: str
	description: str = ""
	class_ids: list[str] = field(default_factory=list)
	properties: list[Property] = field(default_factory=list)


@dataclass
class MaterialLot:
	id: str
	definition_id: str = ""
	description: str = ""
	status: str = ""
	storage_location: str = ""
	quantity: Quantity | None = None
	properties: list[Property] = field(default_factory=list)
	# Further quantities of the same lot in other units (B2MML allows several Quantity elements).
	other_quantities: list[Quantity] = field(default_factory=list)


@dataclass
class PersonnelClass:
	id: str
	description: str = ""
	properties: list[Property] = field(default_factory=list)


@dataclass
class Person:
	id: str
	description: str = ""
	class_ids: list[str] = field(default_factory=list)
	properties: list[Property] = field(default_factory=list)


@dataclass
class ResourceSpec:
	"""A personnel, equipment or material specification of a process segment (5.8), or a personnel,
	equipment or material requirement of a segment requirement (6.2.4). `kind` says which."""

	kind: str  # "personnel" | "equipment" | "material"
	id: str = ""
	class_ids: list[str] = field(default_factory=list)
	object_ids: list[str] = field(default_factory=list)  # PersonID / EquipmentID / MaterialDefinitionID
	lot_ids: list[str] = field(default_factory=list)  # material only
	use: str = ""
	quantity: Quantity | None = None
	description: str = ""


@dataclass
class ProcessSegment:
	id: str
	description: str = ""
	operations_type: str = "Production"
	parameters: list[Property] = field(default_factory=list)
	specs: list[ResourceSpec] = field(default_factory=list)


@dataclass
class SegmentRequirement:
	id: str
	description: str = ""
	operations_type: str = "Production"
	process_segment_id: str = ""
	earliest_start: str = ""  # ISO 8601 date-time
	latest_end: str = ""
	duration_seconds: float | None = None
	state: str = ""
	parameters: list[Property] = field(default_factory=list)
	requirements: list[ResourceSpec] = field(default_factory=list)


@dataclass
class OperationsRequest:
	id: str
	description: str = ""
	operations_type: str = "Production"
	start: str = ""
	end: str = ""
	priority: int | None = None
	state: str = ""
	segments: list[SegmentRequirement] = field(default_factory=list)


@dataclass
class OperationsSchedule:
	id: str
	description: str = ""
	operations_type: str = "Production"
	start: str = ""
	end: str = ""
	published: str = ""
	requests: list[OperationsRequest] = field(default_factory=list)


@dataclass
class Isa95Document:
	"""Everything one exchange carries. A B2MML document fills the lists for its information type."""

	equipment_classes: list[EquipmentClass] = field(default_factory=list)
	equipment: list[Equipment] = field(default_factory=list)
	material_classes: list[MaterialClass] = field(default_factory=list)
	material_definitions: list[MaterialDefinition] = field(default_factory=list)
	material_lots: list[MaterialLot] = field(default_factory=list)
	personnel_classes: list[PersonnelClass] = field(default_factory=list)
	persons: list[Person] = field(default_factory=list)
	process_segments: list[ProcessSegment] = field(default_factory=list)
	schedules: list[OperationsSchedule] = field(default_factory=list)

	def counts(self) -> dict[str, int]:
		return {
			"equipment_classes": len(self.equipment_classes),
			"equipment": sum(1 for top in self.equipment for _ in top.walk()),
			"material_classes": len(self.material_classes),
			"material_definitions": len(self.material_definitions),
			"material_lots": len(self.material_lots),
			"personnel_classes": len(self.personnel_classes),
			"persons": len(self.persons),
			"process_segments": len(self.process_segments),
			"operations_requests": sum(len(s.requests) for s in self.schedules),
			"segment_requirements": sum(len(r.segments) for s in self.schedules for r in s.requests),
		}


def duration_iso(seconds: float | None) -> str:
	"""Seconds as an ISO 8601 duration (`PT90S`), the form B2MML uses for durations."""
	if seconds is None:
		return ""
	value = round(float(seconds), 3)
	text = f"{value:.3f}".rstrip("0").rstrip(".")
	return f"PT{text}S"


def duration_seconds(text: str | None) -> float | None:
	"""An ISO 8601 duration (`P1DT2H30M`, `PT90S`, `PT1.5H`) as seconds; None when empty.

	Years and months have no fixed length, so a duration that uses them is refused."""
	text = (text or "").strip().upper()
	if not text:
		return None
	if not text.startswith("P"):
		raise ValueError(f"{text!r} is not an ISO 8601 duration")
	body = text[1:]
	date_part, _, time_part = body.partition("T")
	total = 0.0
	units = {"W": 604800, "D": 86400}
	number = ""
	for char in date_part:
		if char.isdigit() or char == ".":
			number += char
		elif char in units and number:
			total += float(number) * units[char]
			number = ""
		else:
			raise ValueError(f"{text!r} has a part FoaMES cannot convert to seconds")
	if number:
		raise ValueError(f"{text!r} is not an ISO 8601 duration")
	units = {"H": 3600, "M": 60, "S": 1}
	for char in time_part:
		if char.isdigit() or char == ".":
			number += char
		elif char in units and number:
			total += float(number) * units[char]
			number = ""
		else:
			raise ValueError(f"{text!r} is not an ISO 8601 duration")
	if number or text in ("P", "PT"):
		raise ValueError(f"{text!r} is not an ISO 8601 duration")
	return total


# The alignment table: each ISA-95 Part 2 object, its clause, and where FoaMES keeps it. `direction`
# says what the B2MML connector does with it. Rendered in docs/isa-95.md and checked by the tests.
MAPPING: tuple[dict[str, str], ...] = (
	{
		"model": "Personnel",
		"clause": "5.4",
		"object": "Personnel class",
		"foames": "Role (the FoaMES roles and SOP Training Role)",
		"direction": "export",
	},
	{
		"model": "Personnel",
		"clause": "5.4",
		"object": "Person",
		"foames": "User holding a FoaMES role",
		"direction": "export",
	},
	{
		"model": "Role-based equipment",
		"clause": "5.5",
		"object": "Equipment (work center level)",
		"foames": "Machine.line; Topology Asset of kind Line or Area",
		"direction": "export, import",
	},
	{
		"model": "Role-based equipment",
		"clause": "5.5",
		"object": "Equipment (work unit level)",
		"foames": "Machine",
		"direction": "export, import",
	},
	{
		"model": "Role-based equipment",
		"clause": "5.5",
		"object": "Equipment class",
		"foames": "Machine.machine_type",
		"direction": "export, import",
	},
	{
		"model": "Physical asset",
		"clause": "5.6",
		"object": "Physical asset",
		"foames": "Machine.asset_reference (written as the machine's PhysicalAssetID)",
		"direction": "export",
	},
	{
		"model": "Material",
		"clause": "5.7",
		"object": "Material class",
		"foames": "Material Handling Profile",
		"direction": "export",
	},
	{
		"model": "Material",
		"clause": "5.7",
		"object": "Material definition",
		"foames": "External Reference of type Item (the ERP item)",
		"direction": "export, import (to the ERP adapter hook)",
	},
	{
		"model": "Material",
		"clause": "5.7",
		"object": "Material lot",
		"foames": "Material Queue Entry batch; External Reference of type Batch",
		"direction": "export, import (to the ERP adapter hook)",
	},
	{
		"model": "Process segment",
		"clause": "5.8",
		"object": "Process segment",
		"foames": "Cycle Time Standard",
		"direction": "export",
	},
	{
		"model": "Operations schedule",
		"clause": "6.2",
		"object": "Operations schedule",
		"foames": "Production Schedule",
		"direction": "export, import",
	},
	{
		"model": "Operations schedule",
		"clause": "6.2.3",
		"object": "Operations request (ERP work order)",
		"foames": "Production Schedule Job rows sharing one job",
		"direction": "export, import",
	},
	{
		"model": "Operations schedule",
		"clause": "6.2.4",
		"object": "Segment requirement (work order operation)",
		"foames": "Production Schedule Job row; Scheduled Operation once scheduled",
		"direction": "export, import",
	},
)
