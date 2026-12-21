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

"""Read QIF measurement results into FoaMES Measurement events. Pure: no Frappe.

QIF (Quality Information Framework, ANSI/DMSC QIF 3.0, published as ISO 23952:2020) is the open
XML format coordinate measuring machines, vision systems and inspection software use to report
what they measured. ISO 23247-4 names it among the formats for exchanging verified digital models
of manufacturing elements. A QIF document reports each measured characteristic as a
``<...CharacteristicMeasurement>`` element (``DiameterCharacteristicMeasurement``,
``PositionCharacteristicMeasurement`` and so on) with a ``Status``, the ``CharacteristicItemId``
it measures, an optional ``TimeStamp`` and ``ActualComponentId``, and for variable
characteristics a ``Value``.

This module reads those measurements, resolves each one's characteristic name (the
``CharacteristicItem``'s ``Name``, else its designator), its nominal target and tolerance
(``CharacteristicNominal`` and ``CharacteristicDefinition``) and the serial number of the part it
was taken on (``ActualComponent``), and turns every numeric measurement into one FoaMES
Measurement event. Measurements without a numeric value (attribute checks, pass or fail only) are
listed as skipped with the reason, so nothing disappears unseen.

The reader is namespace-agnostic and tolerant: it reads what it recognises and ignores the rest,
so QIF 3.x files from different vendors work. A QIF 2.x results file, which reports
``<...CharacteristicActual>`` elements, is refused with a message asking for a QIF 3 export. The
parser refuses a document with a DOCTYPE or entity declaration, whatever its encoding. It was written from the public QIF 3.0 schema documentation; it contains no
QIF schema file and the test documents were written for these tests.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from defusedxml import DefusedXmlException
from defusedxml import ElementTree as ET

MAX_BYTES = 50 * 1024 * 1024
MAX_MEASUREMENTS = 20000
SUFFIX = "CharacteristicMeasurement"
QIF2_SUFFIX = "CharacteristicActual"
ANGULAR = ("Angle", "AngleBetween", "AngleFrom", "AngularCoordinate", "UserDefinedAngular")
TIME_KEYS = ("InspectionEnd", "InspectionStart", "ReportIssueDate")
# What each event keeps of its QIF measurement, under "qif" in the payload.
QIF_KEYS = (
	"characteristic_type",
	"characteristic_item",
	"status",
	"nominal",
	"tolerance_max",
	"tolerance_min",
	"tolerance_is_limit",
	"tolerance_zone",
)


NO_DECLARATIONS = "The document declares a DOCTYPE or entities; QIF documents never need one"


class QifError(ValueError):
	"""A QIF document that cannot be read, with a plain reason."""


@dataclass
class QifResults:
	document_id: str
	measurements: list[dict] = field(default_factory=list)
	skipped: list[dict] = field(default_factory=list)

	def summary(self) -> dict:
		return {
			"document_id": self.document_id,
			"measurements": len(self.measurements),
			"skipped": len(self.skipped),
			"characteristics": sorted({m["characteristic"] for m in self.measurements}),
			"serials": sorted({m["serial"] for m in self.measurements if m["serial"]}),
		}


def _local(tag) -> str:
	return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _child(element, name: str):
	for c in element:
		if _local(c.tag) == name:
			return c
	return None


def _text(element, name: str) -> str | None:
	c = _child(element, name)
	if c is None or c.text is None:
		return None
	return c.text.strip() or None


def _ids(element) -> list[str]:
	"""The ids in a QIF reference array (``<Ids><Id>5</Id></Ids>``) or a single reference."""
	if element is None:
		return []
	found = [e.text.strip() for e in element.iter() if _local(e.tag) == "Id" and e.text and e.text.strip()]
	if not found and element.text and element.text.strip():
		found = element.text.split()
	return found


def _first_id(element) -> str | None:
	"""The first id a reference holds, or None."""
	found = _ids(element)
	return found[0] if found else None


def _status(element) -> str | None:
	status_el = _child(element, "Status")
	if status_el is None:
		return None
	return _text(status_el, "CharacteristicStatusEnum") or _text(status_el, "OtherCharacteristicStatus")


def _value_unit(value_el) -> str | None:
	"""The unit a Value element names in one of its *Unit attributes."""
	return next((v for k, v in value_el.attrib.items() if _local(k).endswith("Unit")), None)


def _number(text) -> float | None:
	try:
		return float(str(text).strip())
	except (TypeError, ValueError):
		return None


def check_safe(data: bytes) -> None:
	if len(data) > MAX_BYTES:
		raise QifError(f"The document is larger than {MAX_BYTES // (1024 * 1024)} MB")
	if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
		raise QifError(NO_DECLARATIONS)


def parse(data: bytes | str) -> QifResults:
	if isinstance(data, str):
		data = data.encode("utf-8")
	check_safe(data)
	try:
		root = ET.fromstring(data, forbid_dtd=True)
	except DefusedXmlException:
		raise QifError(NO_DECLARATIONS) from None
	except ET.ParseError as e:
		raise QifError(f"The document is not well-formed XML: {e}") from None
	return _Reader(root, data).read()


class _Reader:
	def __init__(self, root, data: bytes):
		self.root = root
		self.data = data
		self.items: dict[str, dict] = {}
		self.nominals: dict[str, dict] = {}
		self.definitions: dict[str, dict] = {}
		self.serials: dict[str, str] = {}
		self.units: dict[str, str | None] = {"linear": None, "angular": None}

	def read(self) -> QifResults:
		if _local(self.root.tag) != "QIFDocument":
			raise QifError("The root element is not a QIFDocument")
		document_id = _text(self.root, "QPId") or hashlib.sha256(self.data).hexdigest()[:32]
		self.read_units()
		self.index()
		results = QifResults(document_id=document_id)
		count = 0
		for block in self.root.iter():
			if _local(block.tag) != "MeasurementResults":
				continue
			block_components = _ids(_child(block, "ActualComponentIds"))
			block_time = self.block_time(block)
			measured = _child(block, "MeasuredCharacteristics")
			if measured is None:
				continue
			for element in measured.iter():
				name = _local(element.tag)
				if not name.endswith(SUFFIX) or name == SUFFIX or element.get("id") is None:
					continue
				count += 1
				if count > MAX_MEASUREMENTS:
					raise QifError(f"The document holds more than {MAX_MEASUREMENTS} measurements; split it")
				self.read_measurement(element, block, block_components, block_time, results)
		if count == 0 and any(_local(e.tag).endswith(QIF2_SUFFIX) for e in self.root.iter()):
			raise QifError("The document reports QIF 2 characteristic actuals; export the results as QIF 3")
		return results

	def read_units(self) -> None:
		for e in self.root.iter():
			name = _local(e.tag)
			if name == "LinearUnit" and self.units["linear"] is None:
				self.units["linear"] = _text(e, "UnitName")
			elif name == "AngularUnit" and self.units["angular"] is None:
				self.units["angular"] = _text(e, "UnitName")

	def index(self) -> None:
		for e in self.root.iter():
			name = _local(e.tag)
			ident = e.get("id")
			if ident is None:
				continue
			if name.endswith("CharacteristicItem"):
				designator = _child(e, "CharacteristicDesignator")
				self.items[ident] = {
					"name": _text(e, "Name"),
					"designator": _text(designator, "Designator") if designator is not None else None,
					"nominal": _first_id(_child(e, "CharacteristicNominalId")),
				}
			elif name.endswith("CharacteristicNominal"):
				self.nominals[ident] = {
					"target": _number(_text(e, "TargetValue")),
					"definition": _first_id(_child(e, "CharacteristicDefinitionId")),
				}
			elif name.endswith("CharacteristicDefinition"):
				# Size characteristics carry a Tolerance with MaxValue and MinValue (deviations from
				# the target, or limits when DefinedAsLimit is true); geometric ones a ToleranceValue,
				# the width of the zone.
				tolerance = _child(e, "Tolerance")
				if tolerance is not None:
					self.definitions[ident] = {
						"max": _number(_text(tolerance, "MaxValue")),
						"min": _number(_text(tolerance, "MinValue")),
						"limit": (_text(tolerance, "DefinedAsLimit") or "").lower() == "true",
					}
				else:
					self.definitions[ident] = {"zone": _number(_text(e, "ToleranceValue"))}
			elif name == "ActualComponent":
				serial = _text(e, "SerialNumber")
				if serial:
					self.serials[ident] = serial

	@staticmethod
	def block_time(block) -> str | None:
		trace = _child(block, "InspectionTraceability")
		if trace is None:
			return None
		for key in TIME_KEYS:
			value = _text(trace, key)
			if value:
				return value
		return None

	def read_measurement(self, element, block, block_components, block_time, results: QifResults) -> None:
		kind = _local(element.tag)[: -len(SUFFIX)]
		mid = element.get("id")
		item_id = _first_id(_child(element, "CharacteristicItemId"))
		item = self.items.get(item_id or "", {})
		name = item.get("name") or item.get("designator") or f"{kind} {item_id or mid}"
		status = _status(element)
		value_el = _child(element, "Value")
		value = _number(value_el.text) if value_el is not None else None
		if value_el is None or value is None:
			results.skipped.append(
				{
					"id": mid,
					"characteristic": name,
					"status": status,
					"reason": "no numeric value (attribute check)",
				}
			)
			return
		unit = _value_unit(value_el) or self.units["angular" if kind in ANGULAR else "linear"]
		nominal = self.nominals.get(item.get("nominal") or "", {})
		definition = self.definitions.get(nominal.get("definition") or "", {})
		results.measurements.append(
			{
				"id": mid,
				"results_id": block.get("id"),
				"characteristic": name,
				"characteristic_type": kind,
				"characteristic_item": item_id,
				"value": value,
				"unit": unit,
				"status": status,
				"timestamp": _text(element, "TimeStamp") or block_time,
				"serial": self.serial_for(element, block_components),
				"nominal": nominal.get("target"),
				"tolerance_max": definition.get("max"),
				"tolerance_min": definition.get("min"),
				"tolerance_is_limit": definition.get("limit") or None,
				"tolerance_zone": definition.get("zone"),
			}
		)

	def serial_for(self, element, block_components: list[str]) -> str | None:
		"""The serial of the part a measurement names. A measurement that names no part takes the
		serial of its block's part when the block names exactly one."""
		component = _first_id(_child(element, "ActualComponentId"))
		if component is None and len(block_components) == 1:
			component = block_components[0]
		return self.serials.get(component) if component else None


def _event_id(source_id: str, document_id: str, m: dict) -> str:
	key = f"qif:{source_id}:{document_id}:{m['results_id'] or ''}:{m['id']}"
	if len(key) <= 140:
		return key
	return f"qif:{hashlib.sha256(key.encode('utf-8')).hexdigest()}"


def to_events(
	results: QifResults,
	*,
	source_id: str,
	unit_type: str = "Serial",
	timestamp: str | None = None,
	name_prefix: str = "",
) -> list[dict]:
	"""One Measurement event per numeric measurement, in the machine-event format. A measurement
	without its own time takes ``timestamp`` (else the time FoaMES receives it). The event id is
	built from the machine's source id and the QIF document and measurement ids, so importing the
	same file twice for one machine stores each reading once, and an import for another machine
	stays separate."""
	slug = unit_type.strip().lower().replace(" ", "-")
	events = []
	for m in results.measurements:
		event = {
			"machine": source_id,
			"type": "Measurement",
			"name": f"{name_prefix}{m['characteristic']}",
			"value": m["value"],
			"id": _event_id(source_id, results.document_id, m),
			"qif": {k: m[k] for k in QIF_KEYS if m[k] is not None},
		}
		if m["unit"]:
			event["unit"] = m["unit"]
		ts = m["timestamp"] or timestamp
		if ts:
			event["timestamp"] = ts
		if m["serial"]:
			event["foames_unit"] = f"{slug}:{m['serial']}"
		events.append(event)
	return events
