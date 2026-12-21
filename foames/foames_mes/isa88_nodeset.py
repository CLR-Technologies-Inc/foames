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


"""Build the FoaMES ISA-88 OPC UA information model as a NodeSet2 XML document.

The model gives a batch controller, a PLC or a gateway one shape to publish procedural elements in:

- `ProceduralStateMachineType`, a FiniteStateMachineType (OPC 10000-16) with the twelve ISA-88
  states, a transition for every command and automatic completion in foames.foames_mes.isa88, and
  one optional method per command, each the cause of its transitions;
- `ProceduralElementType` (abstract) with that state machine and the properties FoaMES reads:
  BatchID, ElementID, RecipeID, EquipmentID (the ISA-95 equipment ID of the unit), StartTime and
  EndTime; and its four subtypes ProcedureType, UnitProcedureType, OperationType and PhaseType.

Run `python -m foames.foames_mes.isa88_nodeset > docs/opcua/FoaMES.ISA88.NodeSet2.xml` after a change;
a test holds the committed file to this builder.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET  # nosec B405 # skipcq: BAN-B405 -- builds XML only, parses nothing

from foames.foames_mes import isa88

MODEL_URI = "urn:foames:opcua:isa88"
MODEL_VERSION = "1.0.0"
PUBLICATION_DATE = "2026-12-21T00:00:00Z"
UA_NS = "http://opcfoundation.org/UA/2011/03/UANodeSet.xsd"  # NOSONAR -- XML namespace names
TYPES_NS = "http://opcfoundation.org/UA/2008/02/Types.xsd"  # NOSONAR
UA_MODEL = "http://opcfoundation.org/UA/"  # NOSONAR

# Base nodes of namespace 0 (OPC 10000-3/-5/-16).
ALIASES = {
	"UInt32": "i=7",
	"String": "i=12",
	"DateTime": "i=13",
	"NodeId": "i=17",
	"LocalizedText": "i=21",
	"HasModellingRule": "i=37",
	"HasTypeDefinition": "i=40",
	"HasSubtype": "i=45",
	"HasProperty": "i=46",
	"HasComponent": "i=47",
	"FromState": "i=51",
	"ToState": "i=52",
	"HasCause": "i=53",
}
BASE_OBJECT_TYPE = "i=58"
PROPERTY_TYPE = "i=68"
FINITE_STATE_MACHINE_TYPE = "i=2771"
FINITE_STATE_VARIABLE_TYPE = "i=2760"
STATE_TYPE = "i=2307"
INITIAL_STATE_TYPE = "i=2309"
TRANSITION_TYPE = "i=2310"
MANDATORY = "i=78"
OPTIONAL = "i=80"

ELEMENT_PROPERTIES = (
	# (browse name, data type, modelling rule, description)
	("BatchID", "String", MANDATORY, "The batch this element runs for"),
	(
		"ElementID",
		"String",
		MANDATORY,
		"The procedure, unit procedure, operation or phase name in the recipe",
	),
	("RecipeID", "String", OPTIONAL, "The master or control recipe the element belongs to"),
	("EquipmentID", "String", OPTIONAL, "ISA-95 equipment ID of the unit or equipment module that runs it"),
	("StartTime", "DateTime", OPTIONAL, "When the element entered Running"),
	("EndTime", "DateTime", OPTIONAL, "When the element reached Complete, Stopped or Aborted"),
)
ELEMENT_SUBTYPES = (
	("ProcedureType", "A procedure: the strategy for making one batch"),
	("UnitProcedureType", "A unit procedure: the operations that run on one unit"),
	("OperationType", "An operation: a major processing sequence on one unit"),
	("PhaseType", "A phase: the smallest procedural element, run by equipment control"),
)


class _Builder:
	def __init__(self):
		self.next_id = 1000
		self.nodes: list[ET.Element] = []

	def new_id(self) -> str:
		self.next_id += 1
		return f"ns=1;i={self.next_id}"

	def node(
		self, kind: str, node_id: str, browse_name: str, description: str = "", base: bool = False, **attrs
	) -> ET.Element:
		"""A node of this model. `base` keeps the browse name in namespace 0, for the children the
		OPC UA base types already define (CurrentState, Id, StateNumber, TransitionNumber)."""
		qualified = browse_name if base else f"1:{browse_name}"
		element = ET.Element(f"UA{kind}", {"NodeId": node_id, "BrowseName": qualified, **attrs})
		ET.SubElement(element, "DisplayName").text = browse_name
		if description:
			ET.SubElement(element, "Description").text = description
		ET.SubElement(element, "References")
		self.nodes.append(element)
		return element

	@staticmethod
	def ref(element: ET.Element, ref_type: str, target: str, forward: bool = True) -> None:
		attrs = {"ReferenceType": ref_type}
		if not forward:
			attrs["IsForward"] = "false"
		references = element.find("References")
		if references is None:
			raise ValueError(f"{element.attrib['NodeId']} has no References element")
		ET.SubElement(references, "Reference", attrs).text = target

	def child(self, parent: ET.Element, ref_type: str, child: ET.Element) -> None:
		self.ref(parent, ref_type, child.attrib["NodeId"])
		self.ref(child, ref_type, parent.attrib["NodeId"], forward=False)
		child.set("ParentNodeId", parent.attrib["NodeId"])

	def property(self, parent, name, data_type, rule=None, value=None, description="", base=False):
		prop = self.node("Variable", self.new_id(), name, description, base=base, DataType=data_type)
		self.ref(prop, "HasTypeDefinition", PROPERTY_TYPE)
		if rule:
			self.ref(prop, "HasModellingRule", rule)
		if value is not None:
			holder = ET.SubElement(prop, "Value")
			ET.SubElement(holder, f"{{{TYPES_NS}}}{data_type}").text = str(value)
		self.child(parent, "HasProperty", prop)
		return prop


def build() -> str:
	"""The NodeSet2 XML text of the model."""
	b = _Builder()

	machine = b.node(
		"ObjectType",
		b.new_id(),
		"ProceduralStateMachineType",
		"The ISA-88 procedural element state model: states, command and automatic transitions, commands",
	)
	b.ref(machine, "HasSubtype", FINITE_STATE_MACHINE_TYPE, forward=False)

	methods = {}
	for command in isa88.COMMANDS:
		method = b.node("Method", b.new_id(), command, f"Request the {command} command")
		b.ref(method, "HasModellingRule", OPTIONAL)
		b.child(machine, "HasComponent", method)
		methods[command] = method.attrib["NodeId"]

	states = {}
	for name, number in isa88.STATES.items():
		state = b.node("Object", b.new_id(), name)
		b.ref(state, "HasTypeDefinition", INITIAL_STATE_TYPE if name == isa88.INITIAL_STATE else STATE_TYPE)
		b.child(machine, "HasComponent", state)
		b.property(state, "StateNumber", "UInt32", value=number, base=True)
		states[name] = state

	transitions: list[tuple[str, str | None, str]] = [
		(f, c, t) for (f, c), t in isa88.COMMAND_TRANSITIONS.items()
	]
	transitions += [(f, None, t) for f, t in isa88.AUTOMATIC_TRANSITIONS.items()]
	for number, (source, cause, target) in enumerate(transitions, start=1):
		transition = b.node("Object", b.new_id(), f"{source}To{target}")
		b.ref(transition, "HasTypeDefinition", TRANSITION_TYPE)
		b.child(machine, "HasComponent", transition)
		b.property(transition, "TransitionNumber", "UInt32", value=number, base=True)
		b.ref(transition, "FromState", states[source].attrib["NodeId"])
		b.ref(transition, "ToState", states[target].attrib["NodeId"])
		if cause:
			b.ref(transition, "HasCause", methods[cause])

	element_type = b.node(
		"ObjectType",
		b.new_id(),
		"ProceduralElementType",
		"An ISA-88 procedural element, with its state machine and the batch it runs for",
		IsAbstract="true",
	)
	b.ref(element_type, "HasSubtype", BASE_OBJECT_TYPE, forward=False)
	state_machine = b.node("Object", b.new_id(), "StateMachine", "The element's ISA-88 state")
	b.ref(state_machine, "HasTypeDefinition", machine.attrib["NodeId"])
	b.ref(state_machine, "HasModellingRule", MANDATORY)
	b.child(element_type, "HasComponent", state_machine)
	current = b.node("Variable", b.new_id(), "CurrentState", base=True, DataType="LocalizedText")
	b.ref(current, "HasTypeDefinition", FINITE_STATE_VARIABLE_TYPE)
	b.ref(current, "HasModellingRule", MANDATORY)
	b.child(state_machine, "HasComponent", current)
	b.property(current, "Id", "NodeId", MANDATORY, base=True)
	for name, data_type, rule, description in ELEMENT_PROPERTIES:
		b.property(element_type, name, data_type, rule, description=description)

	for name, description in ELEMENT_SUBTYPES:
		subtype = b.node("ObjectType", b.new_id(), name, description)
		b.ref(subtype, "HasSubtype", element_type.attrib["NodeId"], forward=False)

	ET.register_namespace("", UA_NS)
	ET.register_namespace("uax", TYPES_NS)
	root = ET.Element(f"{{{UA_NS}}}UANodeSet", {"LastModified": PUBLICATION_DATE})
	uris = ET.SubElement(root, f"{{{UA_NS}}}NamespaceUris")
	ET.SubElement(uris, f"{{{UA_NS}}}Uri").text = MODEL_URI
	models = ET.SubElement(root, f"{{{UA_NS}}}Models")
	model = ET.SubElement(
		models,
		f"{{{UA_NS}}}Model",
		{"ModelUri": MODEL_URI, "Version": MODEL_VERSION, "PublicationDate": PUBLICATION_DATE},
	)
	ET.SubElement(
		model,
		f"{{{UA_NS}}}RequiredModel",
		{"ModelUri": UA_MODEL, "Version": "1.04.0", "PublicationDate": "2019-05-01T00:00:00Z"},
	)
	aliases = ET.SubElement(root, f"{{{UA_NS}}}Aliases")
	for alias, node_id in ALIASES.items():
		ET.SubElement(aliases, f"{{{UA_NS}}}Alias", {"Alias": alias}).text = node_id
	for node in b.nodes:
		_qualify(node)
		root.append(node)
	ET.indent(root)
	return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def _qualify(element: ET.Element) -> None:
	for item in element.iter():
		if not item.tag.startswith("{"):
			item.tag = f"{{{UA_NS}}}{item.tag}"


if __name__ == "__main__":
	print(build(), end="")
