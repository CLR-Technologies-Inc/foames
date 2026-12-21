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

"""AutomationML (IEC 62714, CAEX IEC 62424) export and import of the topology graph. Pure: no Frappe.

AutomationML is the open engineering exchange format plant engineering tools use for plant
topology; ISO 23247-4 lists it among the formats for exchanging digital models. Its top-level
format is CAEX: an ``InstanceHierarchy`` of nested ``InternalElement``s (the plant objects), each
with ``Attribute``s and ``ExternalInterface``s, joined by ``InternalLink``s between interfaces.

Export (``to_caex``) writes the graph as one CAEX 3.0 document:

* every asset is an ``InternalElement`` nested under its Part Of parent, with a stable ID derived
  from the asset id, the attributes ``FoaMESAssetId``, ``Kind``, ``Layer``, ``Status``,
  ``LastSeen``, ``Tenant`` and ``Provider``, a role from the AutomationML base role library and one
  ``Connection`` interface;
* every link and Signal Binding is an ``InternalLink`` between the two assets' interfaces, named
  ``<link type>:<n>`` (``Pipe:3``, ``Measured At:7``), held by one wrapper element so a link can
  join assets under different parents.

Import (``from_caex``) reads a CAEX 2.15 or 3.0 document from any AutomationML tool into a
topology collector report: elements become assets (their id is the ``FoaMESAssetId`` attribute
when present, else ``aml:`` and the element's name path), nesting becomes Part Of, links become
Topology Links or Signal Bindings. An element's ``Tenant`` and ``LastSeen`` attributes carry over
to its asset, so a file exported from one site keeps its tenant labels. The kind comes from a ``Kind`` attribute, else from the element's
role, else Equipment. The report then goes through the same checks as any collector's, so an
import never overwrites what the built-in sync, another provider or a person owns.

The reader refuses a DOCTYPE or entity declaration, whatever the document's encoding. It was written from the public descriptions
of CAEX and the AutomationML base libraries; it contains no schema file from either.
"""

from __future__ import annotations

import uuid
import xml.etree.ElementTree as XW  # nosec B405 # skipcq: BAN-B405 -- writing only; reading goes through defusedxml
from datetime import datetime

from defusedxml import DefusedXmlException
from defusedxml import ElementTree as ET

from foames.foames_topology import model

# The CAEX XML namespace name: an identifier the format fixes, never fetched over the network.
CAEX_NS = "http://www.dke.de/CAEX"  # NOSONAR
NAMESPACE = uuid.UUID("5b7f3c0e-6a8e-4d0b-9a35-2f3a0c4e7d11")
MAX_BYTES = 50 * 1024 * 1024
MAX_ELEMENTS = 5000
ROOT_ATTRIBUTE = "FoaMESTopologyRoot"
ID_ATTRIBUTE = "FoaMESAssetId"
# Attributes FoaMES maps to asset fields; the rest are kept as free attributes.
RESERVED_ATTRIBUTES = frozenset((ID_ATTRIBUTE, "Kind", "Layer", "Status", "Tenant", "Provider", "LastSeen"))
INTERFACE_CLASS = "AutomationMLInterfaceClassLib/AutomationMLBaseInterface"
BASE_ROLE = "AutomationMLBaseRoleClassLib/AutomationMLBaseRole"
STRUCTURE_KINDS = ("Site", "Area", "Line")
# Binding edges are exported under the label the graph draws them with.
BINDING_NAMES = {label: direction for direction, label in model.DIRECTIONS.items()}
# Words in a role or interface class path that suggest a link or asset kind on import.
ROLE_HINTS = (
	("Structure", "Area"),
	("Site", "Site"),
	("Line", "Line"),
	("Machine", "Machine"),
	("Robot", "Machine"),
	("Valve", "Valve"),
	("Sensor", "Instrument"),
	("Instrument", "Instrument"),
	("Pipe", "Piping"),
	("Network", "Network Device"),
	("Resource", "Equipment"),
)
INTERFACE_HINTS = (
	("Signal", "Wiring"),
	("Communication", "Network"),
	("Network", "Network"),
	("Pipe", "Pipe"),
	("Fluid", "Pipe"),
	("Material", "Material Flow"),
	("Product", "Material Flow"),
)


NO_DECLARATIONS = "The document declares a DOCTYPE or entities; CAEX files never need one"


class AutomationMLError(ValueError):
	"""A document that cannot be read, with a plain reason."""


# Export ------------------------------------------------------------------------------------------


def element_id(asset_id: str) -> str:
	return str(uuid.uuid5(NAMESPACE, f"asset:{asset_id}"))


def interface_id(asset_id: str) -> str:
	return str(uuid.uuid5(NAMESPACE, f"interface:{asset_id}"))


def wrapper_id(title: str) -> str:
	"""The wrapper element's ID, from a name space of its own, so no asset id can produce it."""
	return str(uuid.uuid5(NAMESPACE, f"wrapper:{title}"))


def xml_datetime(value) -> str | None:
	"""A stored datetime (an object, or "YYYY-MM-DD HH:MM:SS[.ffffff]") as an xs:dateTime."""
	if value in (None, ""):
		return None
	if isinstance(value, datetime):
		return value.isoformat(timespec="seconds")
	text = str(value).strip()
	try:
		return datetime.fromisoformat(text).isoformat(timespec="seconds")
	except ValueError:
		return None


def stored_datetime(value: str | None) -> str | None:
	"""An xs:dateTime from a file as the naive "YYYY-MM-DD HH:MM:SS" the topology stores; a value with
	a zone or offset is left out, because the site's zone is not known here."""
	if not value:
		return None
	try:
		parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
	except ValueError:
		return None
	return None if parsed.tzinfo else parsed.strftime("%Y-%m-%d %H:%M:%S")


def _attribute(parent, name: str, value, data_type: str = "xs:string") -> None:
	if value in (None, ""):
		return
	attr = XW.SubElement(parent, "Attribute", Name=name, AttributeDataType=data_type)
	XW.SubElement(attr, "Value").text = str(value)


def _role(node: dict) -> str:
	if node["layer"] != model.PHYSICAL:
		return BASE_ROLE
	return f"{BASE_ROLE}/{'Structure' if node['kind'] in STRUCTURE_KINDS else 'Resource'}"


def _sibling_name(name: str, asset_id: str, names_used: set) -> str:
	"""``name``, else a variant no sibling uses yet (CAEX wants sibling names unique)."""
	if name not in names_used:
		return name
	candidate = f"{name} ({asset_id})"
	counter = 1
	while candidate in names_used:
		counter += 1
		candidate = f"{name} ({asset_id}) {counter}"
	return candidate


def _element(parent, node: dict, names_used: set) -> XW.Element:
	name = _sibling_name(node.get("title") or node["id"], node["id"], names_used)
	names_used.add(name)
	el = XW.SubElement(parent, "InternalElement", Name=name, ID=element_id(node["id"]))
	_attribute(el, ID_ATTRIBUTE, node["id"])
	_attribute(el, "Kind", node.get("kind"))
	_attribute(el, "Layer", node.get("layer"))
	_attribute(el, "Status", node.get("status"))
	_attribute(el, "LastSeen", xml_datetime(node.get("last_seen")), "xs:dateTime")
	_attribute(el, "Tenant", node.get("tenant"))
	_attribute(el, "Provider", node.get("provider"))
	XW.SubElement(
		el,
		"ExternalInterface",
		Name="Connection",
		ID=interface_id(node["id"]),
		RefBaseClassPath=INTERFACE_CLASS,
	)
	XW.SubElement(el, "RoleRequirements", RefBaseRoleClassPath=_role(node))
	return el


def to_caex(
	nodes: list[dict],
	edges: list[dict],
	*,
	file_name: str = "foames-topology.aml",
	written_at: str = "",
	origin_version: str = "",
	title: str = "FoaMES topology",
) -> str:
	"""A CAEX 3.0 document for graph nodes and edges as graph_dict() returns them."""
	by_id = {n["id"]: n for n in nodes}
	children: dict[str | None, list[dict]] = {}
	for n in nodes:
		parent = n.get("parent") if n.get("parent") in by_id else None
		children.setdefault(parent, []).append(n)
	root = XW.Element("CAEXFile", xmlns=CAEX_NS, SchemaVersion="3.0", FileName=file_name)
	info = {"OriginName": "FoaMES", "OriginID": "foames-topology", "OriginVersion": origin_version or "0"}
	if written_at:
		info["LastWritingDateTime"] = written_at
	XW.SubElement(root, "SourceDocumentInformation", info)
	hierarchy = XW.SubElement(root, "InstanceHierarchy", Name=title)
	wrapper = XW.SubElement(hierarchy, "InternalElement", Name=title, ID=wrapper_id(title))
	_attribute(wrapper, ROOT_ATTRIBUTE, "true", "xs:boolean")

	def place(parent_el, parent_id, seen):
		used: set = set()
		for node in sorted(children.get(parent_id, []), key=lambda n: n["id"]):
			if node["id"] in seen:
				continue
			seen.add(node["id"])
			place(_element(parent_el, node, used), node["id"], seen)

	place(wrapper, None, set())
	counter = 0
	for edge in sorted(edges, key=lambda e: e["id"]):
		if edge["type"] == "Contains" or edge["source"] not in by_id or edge["target"] not in by_id:
			continue
		counter += 1
		XW.SubElement(
			wrapper,
			"InternalLink",
			Name=f"{edge['type']}:{counter}",
			RefPartnerSideA=interface_id(edge["source"]),
			RefPartnerSideB=interface_id(edge["target"]),
		)
	XW.indent(root)
	return '<?xml version="1.0" encoding="utf-8"?>\n' + XW.tostring(root, encoding="unicode") + "\n"


# Import ------------------------------------------------------------------------------------------


def _local(tag) -> str:
	return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _children(el, name: str):
	return [c for c in el if _local(c.tag) == name]


def _attributes(el) -> dict:
	out = {}
	for a in _children(el, "Attribute"):
		value = next((c.text for c in a if _local(c.tag) == "Value"), None)
		if a.get("Name") and value is not None and value.strip():
			out[a.get("Name")] = value.strip()
	return out


def _roles(el) -> list[str]:
	paths = [c.get("RefBaseRoleClassPath") or "" for c in _children(el, "RoleRequirements")]
	paths += [c.get("RefRoleClassPath") or "" for c in _children(el, "SupportedRoleClass")]
	paths.append(el.get("RefBaseSystemUnitPath") or "")
	return [p for p in paths if p]


def _interfaces(el):
	"""The element's own interfaces, including ones nested in an interface, not its children's."""
	for iface in _children(el, "ExternalInterface"):
		yield iface
		yield from _interfaces(iface)


def _hint(paths: list[str], hints) -> str | None:
	for path in paths:
		last = path.rsplit("/", 1)[-1]
		for word, value in hints:
			if word.lower() in last.lower():
				return value
	return None


def _kind(attrs: dict, el) -> str:
	if attrs.get("Kind") in model.KINDS:
		return attrs["Kind"]
	return _hint(_roles(el), ROLE_HINTS) or "Equipment"


def from_caex(data: bytes | str, *, id_prefix: str = "aml:") -> dict:
	"""A topology report (without provider) from a CAEX document: assets, links and bindings, and
	the items that could not be read, each with a reason."""
	if isinstance(data, str):
		data = data.encode("utf-8")
	if len(data) > MAX_BYTES:
		raise AutomationMLError(f"The document is larger than {MAX_BYTES // (1024 * 1024)} MB")
	if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
		raise AutomationMLError(NO_DECLARATIONS)
	try:
		root = ET.fromstring(data, forbid_dtd=True)
	except DefusedXmlException:
		raise AutomationMLError(NO_DECLARATIONS) from None
	except ET.ParseError as e:
		raise AutomationMLError(f"The document is not well-formed XML: {e}") from None
	if _local(root.tag) != "CAEXFile":
		raise AutomationMLError("The root element is not a CAEXFile")
	return _Reader(id_prefix).read(root)


def _element_name(el) -> str:
	return el.get("Name") or el.get("ID") or "element"


class _Reader:
	def __init__(self, id_prefix: str):
		self.id_prefix = id_prefix
		self.assets: list[dict] = []
		self.by_element: dict[str, str] = {}  # CAEX element ID -> asset id
		self.interfaces: dict[str, tuple[str, str]] = {}  # interface ID -> (asset id, class path)
		self.by_name_iface: dict[str, tuple[str, str]] = {}  # "ElementID:Interface" (CAEX 2.15)
		self.layer_of: dict[str, str] = {}
		self.raw_links: list[tuple[str, str, str]] = []
		self.rejected: list[dict] = []

	def read(self, root) -> dict:
		for hierarchy in _children(root, "InstanceHierarchy"):
			self.walk(hierarchy, None, [hierarchy.get("Name") or "plant"])
		links, bindings = self.resolve_links()
		return {"assets": self.assets, "links": links, "bindings": bindings, "rejected": self.rejected}

	def walk(self, parent_el, parent_asset, path: list[str]) -> None:
		for el in _children(parent_el, "InternalElement"):
			self.collect_links(el)
			attrs = _attributes(el)
			if attrs.get(ROOT_ATTRIBUTE) == "true":  # FoaMES's own wrapper: not an asset
				self.walk(el, parent_asset, path)
			else:
				self.visit(el, attrs, parent_asset, path)

	def visit(self, el, attrs: dict[str, str], parent_asset, path: list[str]) -> None:
		if len(self.assets) >= MAX_ELEMENTS:
			raise AutomationMLError(f"The document holds more than {MAX_ELEMENTS} elements; split it")
		name = _element_name(el)
		asset_id = attrs.get(ID_ATTRIBUTE) or f"{self.id_prefix}{'/'.join([*path, name])}"
		if len(asset_id) > 140:
			self.rejected.append(
				{"type": "asset", "id": asset_id[:60], "reason": "id longer than 140 characters"}
			)
			return
		self.add_asset(el, attrs, asset_id, name, parent_asset)
		self.walk(el, asset_id, [*path, name])

	def add_asset(self, el, attrs: dict[str, str], asset_id: str, name: str, parent_asset) -> None:
		kind = _kind(attrs, el)
		layer: str = attrs.get("Layer") or ""
		if layer not in model.LAYERS:
			layer = model.kind_layer(kind) or model.PHYSICAL
		asset = {
			"asset_id": asset_id,
			"title": name,
			"kind": kind,
			"layer": layer,
			"attributes": {
				"aml_id": el.get("ID"),
				**{k: v for k, v in attrs.items() if k not in RESERVED_ATTRIBUTES},
			},
		}
		if attrs.get("Status") in model.STATUSES:
			asset["status"] = attrs["Status"]
		if attrs.get("Tenant"):
			asset["tenant"] = attrs["Tenant"]
		last_seen = stored_datetime(attrs.get("LastSeen"))
		if last_seen:
			asset["last_seen"] = last_seen
		if parent_asset:
			asset["parent_asset"] = parent_asset
		self.assets.append(asset)
		self.layer_of[asset_id] = layer
		self.index_interfaces(el, asset_id)

	def index_interfaces(self, el, asset_id: str) -> None:
		caex_id = el.get("ID")
		if caex_id:
			self.by_element[caex_id] = asset_id
		for iface in _interfaces(el):
			entry = (asset_id, iface.get("RefBaseClassPath") or "")
			iface_id, iface_name = iface.get("ID"), iface.get("Name")
			if iface_id:
				self.interfaces[iface_id] = entry
			if caex_id and iface_name:
				self.by_name_iface[f"{caex_id}:{iface_name}"] = entry

	def collect_links(self, el) -> None:
		for link in _children(el, "InternalLink"):
			self.raw_links.append(
				(link.get("Name") or "", link.get("RefPartnerSideA") or "", link.get("RefPartnerSideB") or "")
			)

	def endpoint(self, ref: str):
		return self.interfaces.get(ref) or self.by_name_iface.get(ref)

	def link_type(self, name: str, a, b) -> str:
		prefix = name.split(":", 1)[0].strip()
		if prefix in model.LINK_TYPES and prefix != "Contains":
			return prefix
		if model.DATA in (self.layer_of.get(a[0]), self.layer_of.get(b[0])):
			return "Data Flow"
		return _hint([a[1], b[1]], INTERFACE_HINTS) or "Material Flow"

	def resolve_links(self) -> tuple[list[dict], list[dict]]:
		links, bindings = [], []
		for name, side_a, side_b in self.raw_links:
			a, b = self.endpoint(side_a), self.endpoint(side_b)
			if a is None or b is None:
				self.rejected.append(
					{
						"type": "link",
						"id": name,
						"reason": "an end does not resolve to an interface in the document",
					}
				)
				continue
			if a[0] == b[0]:
				continue
			prefix = name.split(":", 1)[0].strip()
			if prefix in BINDING_NAMES:
				bindings.append({"signal": a[0], "physical_asset": b[0], "direction": BINDING_NAMES[prefix]})
				continue
			links.append({"from_asset": a[0], "to_asset": b[0], "link_type": self.link_type(name, a, b)})
		return links, bindings
