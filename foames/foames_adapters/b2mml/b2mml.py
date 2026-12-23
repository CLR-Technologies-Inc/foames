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


"""B2MML (Business To Manufacturing Markup Language) reader and writer for the ISA-95 objects in isa95.

B2MML is the XML implementation of ISA-95 published by MESA International. The Business To
Manufacturing Markup Language (B2MML) is used courtesy of MESA International. This module contains
none of its schema files; it writes elements in the order the V0700 schemas declare them and reads any
B2MML release by local element name, so V0401 (wbf.org), V0600 and V07xx (mesa.org) documents load.

A document carries one information type. `to_b2mml` writes it either as the bare data element
(`EquipmentInformation`) or wrapped in a transaction verb (`SyncEquipmentInformation` with an
ApplicationArea and a DataArea), which is what middleware and ERP connectors usually exchange.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET  # nosec B405 # skipcq: BAN-B405 -- builders only; parse() uses defusedxml
from datetime import datetime, timezone

from defusedxml import ElementTree as SafeET

from foames.foames_adapters.b2mml.isa95 import (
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
	duration_iso,
	duration_seconds,
)

NAMESPACE = "http://www.mesa.org/xml/B2MML"  # NOSONAR -- an XML namespace name, never fetched
RELEASE_ID = "7.01"
NAMESPACE_PREFIXES = ("http://www.mesa.org/xml/B2MML", "http://www.wbf.org/xml/B2MML")  # NOSONAR
MAX_BYTES = 16 * 1024 * 1024
MAX_ELEMENTS = 250_000
# Nested equipment and segment requirements are read recursively; real hierarchies stay far below this.
MAX_DEPTH = 64

INFORMATION_TYPES = {
	"equipment": "EquipmentInformation",
	"material": "MaterialInformation",
	"personnel": "PersonnelInformation",
	"process_segment": "ProcessSegmentInformation",
	"operations_schedule": "OperationsSchedule",
}
VERBS = ("Sync", "Process", "Show", "Change", "Acknowledge", "Respond", "Get", "Cancel")
NOUNS = frozenset(
	{
		"EquipmentInformation",
		"Equipment",
		"EquipmentClass",
		"MaterialInformation",
		"MaterialClass",
		"MaterialDefinition",
		"MaterialLot",
		"PersonnelInformation",
		"Person",
		"PersonnelClass",
		"ProcessSegmentInformation",
		"ProcessSegment",
		"OperationsSchedule",
		"OperationsRequest",
	}
)


class B2MMLError(ValueError):
	"""The text is not a B2MML document FoaMES can read."""


# ---------------------------------------------------------------------------------------------- write


def to_b2mml(
	doc: Isa95Document,
	information: str,
	verb: str | None = "Sync",
	document_id: str = "",
	published: datetime | None = None,
) -> str:
	"""`doc`'s objects of one information type as B2MML XML text.

	`information` is a key of INFORMATION_TYPES. `verb` wraps the data in a transaction (Sync,
	Process, Show, ...); None or "" writes the bare data element."""
	if information not in INFORMATION_TYPES:
		raise ValueError(f"information must be one of {', '.join(INFORMATION_TYPES)}")
	if verb and verb not in VERBS:
		raise ValueError(f"verb must be one of {', '.join(VERBS)}")
	stamp = (published or datetime.now(timezone.utc)).isoformat()
	ET.register_namespace("", NAMESPACE)
	data = _information_element(doc, information, document_id or f"FoaMES-{information}", stamp)
	if not verb:
		root = data
	else:
		root = ET.Element(_q(verb + INFORMATION_TYPES[information]), {"releaseID": RELEASE_ID})
		area = _sub(root, "ApplicationArea")
		_text(area, "CreationDateTime", stamp)
		data_area = _sub(root, "DataArea")
		_sub(data_area, verb)
		data_area.append(data)
	ET.indent(root)
	return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def _information_element(doc: Isa95Document, information: str, document_id: str, stamp: str) -> ET.Element:
	tag = INFORMATION_TYPES[information]
	root = ET.Element(_q(tag))
	_text(root, "ID", document_id)
	if information == "operations_schedule":
		# One schedule per document; a document with several schedules writes the first and keeps the
		# others' requests under it so nothing is dropped.
		schedule = doc.schedules[0] if doc.schedules else OperationsSchedule(id=document_id)
		requests = [request for s in doc.schedules for request in s.requests]
		root.find(_q("ID")).text = schedule.id or document_id
		_text(root, "Description", schedule.description)
		_text(root, "OperationsType", schedule.operations_type)
		_text(root, "StartTime", schedule.start)
		_text(root, "EndTime", schedule.end)
		_text(root, "PublishedDate", schedule.published or stamp)
		for request in requests:
			_write_request(root, request)
		return root
	_text(root, "PublishedDate", stamp)
	if information == "equipment":
		for equipment in doc.equipment:
			_write_equipment(root, "Equipment", equipment)
		for equipment_class in doc.equipment_classes:
			element = _sub(root, "EquipmentClass")
			_text(element, "ID", equipment_class.id)
			_text(element, "Description", equipment_class.description)
			_text(element, "EquipmentLevel", equipment_class.level)
			_write_properties(element, "EquipmentClassProperty", equipment_class.properties)
	elif information == "material":
		for material_class in doc.material_classes:
			element = _sub(root, "MaterialClass")
			_text(element, "ID", material_class.id)
			_text(element, "Description", material_class.description)
			_write_properties(element, "MaterialClassProperty", material_class.properties)
		for definition in doc.material_definitions:
			element = _sub(root, "MaterialDefinition")
			_text(element, "ID", definition.id)
			_text(element, "Description", definition.description)
			_write_properties(element, "MaterialDefinitionProperty", definition.properties)
			for class_id in definition.class_ids:
				_text(element, "MaterialClassID", class_id)
		for lot in doc.material_lots:
			element = _sub(root, "MaterialLot")
			_text(element, "ID", lot.id)
			_text(element, "Description", lot.description)
			_text(element, "MaterialDefinitionID", lot.definition_id)
			_text(element, "Status", lot.status)
			properties = list(lot.properties)
			if lot.storage_location and not any(p.id == "StorageLocation" for p in properties):
				# V07 types StorageLocation as a resource location structure; a property carries
				# the plain location name portably across releases.
				properties.append(Property(id="StorageLocation", value=lot.storage_location))
			_write_properties(element, "MaterialLotProperty", properties)
			_write_quantity(element, "Quantity", lot.quantity)
			for quantity in lot.other_quantities:
				_write_quantity(element, "Quantity", quantity)
	elif information == "personnel":
		for person in doc.persons:
			element = _sub(root, "Person")
			_text(element, "ID", person.id)
			_text(element, "Description", person.description)
			_write_properties(element, "PersonProperty", person.properties)
			for class_id in person.class_ids:
				_text(element, "PersonnelClassID", class_id)
		for personnel_class in doc.personnel_classes:
			element = _sub(root, "PersonnelClass")
			_text(element, "ID", personnel_class.id)
			_text(element, "Description", personnel_class.description)
			_write_properties(element, "PersonnelClassProperty", personnel_class.properties)
	elif information == "process_segment":
		for segment in doc.process_segments:
			_write_process_segment(root, segment)
	return root


def _write_equipment(parent: ET.Element, tag: str, equipment: Equipment) -> None:
	element = _sub(parent, tag)
	_text(element, "ID", equipment.id)
	_text(element, "Description", equipment.description)
	_text(element, "EquipmentLevel", equipment.level)
	_text(element, "PhysicalAssetID", equipment.physical_asset_id)
	_write_properties(element, "EquipmentProperty", equipment.properties)
	for child in equipment.children:
		_write_equipment(element, "EquipmentChild", child)
	for class_id in equipment.class_ids:
		_text(element, "EquipmentClassID", class_id)


SPEC_TAGS = {
	# kind: (segment specification tag, requirement tag, class id tag, object id tag, use tag)
	"personnel": (
		"PersonnelSegmentSpecification",
		"PersonnelRequirement",
		"PersonnelClassID",
		"PersonID",
		"PersonnelUse",
	),
	"equipment": (
		"EquipmentSegmentSpecification",
		"EquipmentRequirement",
		"EquipmentClassID",
		"EquipmentID",
		"EquipmentUse",
	),
	"material": (
		"MaterialSegmentSpecification",
		"MaterialRequirement",
		"MaterialClassID",
		"MaterialDefinitionID",
		"MaterialUse",
	),
}


def _write_spec(parent: ET.Element, spec: ResourceSpec, requirement: bool) -> None:
	spec_tag, requirement_tag, class_tag, object_tag, use_tag = SPEC_TAGS[spec.kind]
	element = _sub(parent, requirement_tag if requirement else spec_tag)
	if not requirement:
		_text(element, "ID", spec.id or f"{spec.kind}-{len(parent)}")
	for class_id in spec.class_ids:
		_text(element, class_tag, class_id)
	for object_id in spec.object_ids:
		_text(element, object_tag, object_id)
	if spec.kind == "material":
		for lot_id in spec.lot_ids:
			_text(element, "MaterialLotID", lot_id)
	_text(element, "Description", spec.description)
	_text(element, use_tag, spec.use)
	_write_quantity(element, "Quantity", spec.quantity)


def _write_process_segment(parent: ET.Element, segment: ProcessSegment) -> None:
	element = _sub(parent, "ProcessSegment")
	_text(element, "ID", segment.id)
	_text(element, "Description", segment.description)
	_text(element, "OperationsType", segment.operations_type)
	for kind in ("personnel", "equipment", "material"):
		for spec in segment.specs:
			if spec.kind == kind:
				_write_spec(element, spec, requirement=False)
	_write_properties(element, "ProcessSegmentParameter", segment.parameters)


def _write_request(parent: ET.Element, request: OperationsRequest) -> None:
	element = _sub(parent, "OperationsRequest")
	_text(element, "ID", request.id)
	_text(element, "Description", request.description)
	_text(element, "OperationsType", request.operations_type)
	_text(element, "StartTime", request.start)
	_text(element, "EndTime", request.end)
	_text(element, "Priority", "" if request.priority is None else str(request.priority))
	_text(element, "RequestState", request.state)
	for segment in request.segments:
		row = _sub(element, "SegmentRequirement")
		_text(row, "ID", segment.id)
		_text(row, "Description", segment.description)
		_text(row, "OperationsType", segment.operations_type)
		_text(row, "ProcessSegmentID", segment.process_segment_id)
		_text(row, "EarliestStartTime", segment.earliest_start)
		_text(row, "LatestEndTime", segment.latest_end)
		_text(row, "Duration", duration_iso(segment.duration_seconds))
		_text(row, "SegmentState", segment.state)
		_write_properties(row, "SegmentParameter", segment.parameters)
		for kind in ("personnel", "equipment", "material"):
			for spec in segment.requirements:
				if spec.kind == kind:
					_write_spec(row, spec, requirement=True)


def _write_properties(parent: ET.Element, tag: str, properties: list[Property]) -> None:
	for prop in properties:
		element = _sub(parent, tag)
		_text(element, "ID", prop.id)
		_text(element, "Description", prop.description)
		if prop.value not in (None, ""):
			value = _sub(element, "Value")
			_text(value, "ValueString", str(prop.value))
			_text(value, "DataType", prop.data_type)
			_text(value, "UnitOfMeasure", prop.uom)


def _write_quantity(parent: ET.Element, tag: str, quantity: Quantity | None) -> None:
	if quantity is None or quantity.value in (None, ""):
		return
	element = _sub(parent, tag)
	_text(element, "QuantityString", _number_text(quantity.value))
	_text(element, "DataType", "double" if isinstance(quantity.value, int | float) else "string")
	_text(element, "UnitOfMeasure", quantity.uom)


def _number_text(value) -> str:
	if isinstance(value, float) and value.is_integer():
		return str(int(value))
	return str(value)


def _q(tag: str) -> str:
	return f"{{{NAMESPACE}}}{tag}"


def _sub(parent: ET.Element, tag: str) -> ET.Element:
	return ET.SubElement(parent, _q(tag))


def _text(parent: ET.Element, tag: str, value) -> None:
	"""A child with text, or nothing when the value is empty: B2MML optional elements are omitted."""
	if value in (None, ""):
		return
	ET.SubElement(parent, _q(tag)).text = str(value)


# ----------------------------------------------------------------------------------------------- read


def parse(text: str | bytes) -> Isa95Document:
	"""Read a B2MML document (a data element or a transaction) into an Isa95Document."""
	if isinstance(text, str):
		text = text.encode("utf-8")
	if not text or not text.strip():
		raise B2MMLError("The document is empty")
	if len(text) > MAX_BYTES:
		raise B2MMLError(f"The document is larger than {MAX_BYTES // (1024 * 1024)} MiB")
	try:
		root = SafeET.fromstring(text, forbid_dtd=True)
	except SafeET.ParseError as error:
		raise B2MMLError(f"Not well-formed XML: {error}") from error
	except Exception as error:  # defusedxml refuses entities and DTDs with its own exceptions
		raise B2MMLError(f"Refused XML construct: {error.__class__.__name__}") from error
	count = 0
	stack = [(root, 1)]
	while stack:
		element, depth = stack.pop()
		count += 1
		if count > MAX_ELEMENTS:
			raise B2MMLError(f"The document has more than {MAX_ELEMENTS} elements")
		if depth > MAX_DEPTH:
			raise B2MMLError(f"The document nests elements deeper than {MAX_DEPTH} levels")
		stack.extend((child, depth + 1) for child in element)
	namespace = _namespace(root.tag)
	if namespace and not namespace.startswith(NAMESPACE_PREFIXES):
		raise B2MMLError(f"Namespace {namespace} is not a B2MML namespace")
	doc = Isa95Document()
	for noun in _payload(root):
		_read_noun(noun, doc)
	return doc


def _payload(root) -> list:
	name = _local(root.tag)
	if name in NOUNS:
		return [root]
	data_area = _child(root, "DataArea")
	if data_area is None:
		raise B2MMLError(f"<{name}> is neither a B2MML data element nor a transaction with a DataArea")
	nouns = [child for child in data_area if _local(child.tag) in NOUNS]
	if not nouns:
		raise B2MMLError(f"The DataArea of <{name}> holds no object FoaMES reads")
	return nouns


def _read_noun(element, doc: Isa95Document) -> None:
	name = _local(element.tag)
	if name.endswith("Information") or name == "OperationsSchedule":
		if name == "OperationsSchedule":
			doc.schedules.append(_read_schedule(element))
			return
		for child in element:
			if _local(child.tag) in NOUNS:
				_read_noun(child, doc)
		return
	reader = {
		"Equipment": lambda e: doc.equipment.append(_read_equipment(e)),
		"EquipmentClass": lambda e: doc.equipment_classes.append(
			EquipmentClass(
				id=_id(e),
				description=_texts(e, "Description"),
				level=_texts(e, "EquipmentLevel"),
				properties=_read_properties(e, "EquipmentClassProperty"),
			)
		),
		"MaterialClass": lambda e: doc.material_classes.append(
			MaterialClass(
				id=_id(e),
				description=_texts(e, "Description"),
				properties=_read_properties(e, "MaterialClassProperty"),
			)
		),
		"MaterialDefinition": lambda e: doc.material_definitions.append(
			MaterialDefinition(
				id=_id(e),
				description=_texts(e, "Description"),
				class_ids=_all(e, "MaterialClassID"),
				properties=_read_properties(e, "MaterialDefinitionProperty"),
			)
		),
		"MaterialLot": lambda e: doc.material_lots.append(_read_lot(e)),
		"PersonnelClass": lambda e: doc.personnel_classes.append(
			PersonnelClass(
				id=_id(e),
				description=_texts(e, "Description"),
				properties=_read_properties(e, "PersonnelClassProperty"),
			)
		),
		"Person": lambda e: doc.persons.append(
			Person(
				id=_id(e),
				description=_texts(e, "Description") or _texts(e, "PersonName"),
				class_ids=_all(e, "PersonnelClassID"),
				properties=_read_properties(e, "PersonProperty"),
			)
		),
		"ProcessSegment": lambda e: doc.process_segments.append(_read_process_segment(e)),
		"OperationsRequest": lambda e: doc.schedules.append(
			OperationsSchedule(id="", requests=[_read_request(e)])
		),
	}.get(name)
	if reader:
		reader(element)


def _read_lot(element) -> MaterialLot:
	properties = _read_properties(element, "MaterialLotProperty")
	location = _location(element, "StorageLocation")
	if not location:
		location = next((p.value for p in properties if p.id == "StorageLocation"), "")
	quantities = [q for q in (_read_quantity(e) for e in _children(element, "Quantity")) if q is not None]
	return MaterialLot(
		id=_id(element),
		definition_id=_texts(element, "MaterialDefinitionID"),
		description=_texts(element, "Description"),
		status=_texts(element, "Status"),
		storage_location=location,
		quantity=quantities[0] if quantities else None,
		properties=[p for p in properties if p.id != "StorageLocation"],
		other_quantities=quantities[1:],
	)


def _read_equipment(element) -> Equipment:
	return Equipment(
		id=_id(element),
		description=_texts(element, "Description"),
		level=_texts(element, "EquipmentLevel"),
		class_ids=_all(element, "EquipmentClassID"),
		physical_asset_id=_texts(element, "PhysicalAssetID"),
		properties=_read_properties(element, "EquipmentProperty"),
		children=[_read_equipment(child) for child in _children(element, "EquipmentChild")],
	)


def _read_process_segment(element) -> ProcessSegment:
	specs = []
	for kind, (spec_tag, _req, class_tag, object_tag, use_tag) in SPEC_TAGS.items():
		for child in _children(element, spec_tag):
			specs.append(_read_spec(child, kind, class_tag, object_tag, use_tag))
	return ProcessSegment(
		id=_id(element),
		description=_texts(element, "Description"),
		operations_type=_texts(element, "OperationsType") or "Production",
		parameters=_read_properties(element, "ProcessSegmentParameter"),
		specs=specs,
	)


def _read_spec(element, kind: str, class_tag: str, object_tag: str, use_tag: str) -> ResourceSpec:
	return ResourceSpec(
		kind=kind,
		id=_texts(element, "ID"),
		class_ids=_all(element, class_tag),
		object_ids=_all(element, object_tag),
		lot_ids=_all(element, "MaterialLotID") if kind == "material" else [],
		use=_texts(element, use_tag),
		quantity=_read_quantity(_child(element, "Quantity")),
		description=_texts(element, "Description"),
	)


def _read_schedule(element) -> OperationsSchedule:
	return OperationsSchedule(
		id=_texts(element, "ID"),
		description=_texts(element, "Description"),
		operations_type=_texts(element, "OperationsType") or "Production",
		start=_texts(element, "StartTime"),
		end=_texts(element, "EndTime"),
		published=_texts(element, "PublishedDate"),
		requests=[_read_request(child) for child in _children(element, "OperationsRequest")],
	)


def _read_request(element) -> OperationsRequest:
	priority = _texts(element, "Priority")
	try:
		priority_value = int(float(priority)) if priority else None
	except ValueError:
		priority_value = None
	segments = []
	for child in _children(element, "SegmentRequirement"):
		segments.extend(_read_segment(child, parent_id=""))
	return OperationsRequest(
		id=_id(element),
		description=_texts(element, "Description"),
		operations_type=_texts(element, "OperationsType") or "Production",
		start=_texts(element, "StartTime"),
		end=_texts(element, "EndTime"),
		priority=priority_value,
		state=_texts(element, "RequestState"),
		segments=segments,
	)


def _read_segment(element, parent_id: str) -> list[SegmentRequirement]:
	"""A segment requirement and, flattened after it, any nested segment requirements."""
	requirements = []
	for kind, (_spec, req_tag, class_tag, object_tag, use_tag) in SPEC_TAGS.items():
		for child in _children(element, req_tag):
			requirements.append(_read_spec(child, kind, class_tag, object_tag, use_tag))
	try:
		duration = duration_seconds(_texts(element, "Duration"))
	except ValueError as error:
		raise B2MMLError(f"Segment requirement {_texts(element, 'ID')}: {error}") from error
	segment_id = _texts(element, "ID") or parent_id
	segment = SegmentRequirement(
		id=segment_id,
		description=_texts(element, "Description"),
		operations_type=_texts(element, "OperationsType") or "Production",
		process_segment_id=_texts(element, "ProcessSegmentID"),
		earliest_start=_texts(element, "EarliestStartTime"),
		latest_end=_texts(element, "LatestEndTime"),
		duration_seconds=duration,
		state=_texts(element, "SegmentState"),
		parameters=_read_properties(element, "SegmentParameter"),
		requirements=requirements,
	)
	nested = []
	for child in _children(element, "SegmentRequirement"):
		nested.extend(_read_segment(child, segment_id))
	return [segment, *nested]


def _read_properties(element, tag: str) -> list[Property]:
	out = []
	for child in _children(element, tag):
		value = _child(child, "Value")
		out.append(
			Property(
				id=_texts(child, "ID"),
				description=_texts(child, "Description"),
				value=_texts(value, "ValueString") if value is not None else "",
				uom=_texts(value, "UnitOfMeasure") if value is not None else "",
				data_type=(_texts(value, "DataType") if value is not None else "") or "string",
			)
		)
	return out


def _read_quantity(element) -> Quantity | None:
	if element is None:
		return None
	text = _texts(element, "QuantityString")
	if not text:
		return None
	try:
		value: float | str = float(text)
	except ValueError:
		value = text
	return Quantity(value=value, uom=_texts(element, "UnitOfMeasure"))


def _location(element, tag: str) -> str:
	"""A storage location is text in older releases and a ResourceLocation element in V07."""
	child = _child(element, tag)
	if child is None:
		return ""
	if len(child):
		return (
			_texts(child, "EquipmentID") or _texts(child, "PhysicalAssetID") or _texts(child, "Description")
		)
	return (child.text or "").strip()


def _id(element) -> str:
	value = _texts(element, "ID")
	if not value:
		raise B2MMLError(f"<{_local(element.tag)}> has no ID")
	return value


def _local(tag: str) -> str:
	return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _namespace(tag: str) -> str:
	return tag[1:].split("}", 1)[0] if isinstance(tag, str) and tag.startswith("{") else ""


def _children(element, name: str) -> list:
	return [child for child in element if _local(child.tag) == name]


def _child(element, name: str):
	if element is None:
		return None
	for child in element:
		if _local(child.tag) == name:
			return child
	return None


def _texts(element, name: str) -> str:
	"""The text of the first direct child called `name`, stripped; "" when there is none."""
	child = _child(element, name)
	return (child.text or "").strip() if child is not None else ""


def _all(element, name: str) -> list[str]:
	return [(child.text or "").strip() for child in _children(element, name) if (child.text or "").strip()]
