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

"""A read-only MTConnect agent client and parser. Standard library only.

An MTConnect agent answers four documented HTTP GET requests: `probe` (the devices and their data
items), `current` (the latest value of every data item, optionally `at` a sequence number), `sample`
(the buffered changes `from` a sequence number, `count` at most) and `assets`. The bridge uses only
the first three. It never sends anything to the agent but a GET, and an agent has no way to write to
a machine through these requests anyway.

The answers are XML. Namespaces differ between MTConnect versions (1.x and 2.x), so tags are matched
by their local name. A document with a DOCTYPE or an entity declaration is refused before parsing:
MTConnect documents never need one, and refusing them closes entity-expansion attacks from a
compromised or impersonated agent. The parser was written from the public description of the
document structure; no MTConnect schema, example document or agent code is copied here.
"""

from __future__ import annotations

import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET  # nosec B405 # skipcq: BAN-B405 -- defusedxml is preferred below; DOCTYPE and ENTITY are refused before parsing regardless

try:  # defusedxml, when installed, adds its own guards on top of the DOCTYPE refusal below
	from defusedxml.ElementTree import fromstring as _fromstring
except ImportError:  # the standard library parser; safe here because DOCTYPE and ENTITY are refused first
	_fromstring = ET.fromstring
from dataclasses import dataclass, field

MAX_BODY = 32 * 1024 * 1024
_UNSAFE_XML = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
CATEGORIES = {"Samples": "SAMPLE", "Events": "EVENT", "Condition": "CONDITION"}
CONDITION_LEVELS = ("Normal", "Warning", "Fault", "Unavailable")


class AgentError(RuntimeError):
	"""The agent could not be read, or answered with an MTConnectError document.

	`code` is the MTConnect error code (such as OUT_OF_RANGE or NO_DEVICE) when there is one."""

	def __init__(self, message: str, code: str | None = None):
		super().__init__(message)
		self.code = code


@dataclass
class Header:
	instance_id: str
	next_sequence: int | None = None
	first_sequence: int | None = None
	last_sequence: int | None = None
	version: str = ""
	creation_time: str = ""


@dataclass
class DataItem:
	id: str
	type: str
	category: str
	name: str = ""
	sub_type: str = ""
	units: str = ""
	component: str = ""


@dataclass
class Device:
	name: str
	uuid: str
	items: dict[str, DataItem] = field(default_factory=dict)


@dataclass
class Observation:
	device: str
	device_uuid: str
	data_item_id: str
	category: str  # SAMPLE, EVENT or CONDITION
	element: str  # the element's local name: Execution, PartCount, Fault, ...
	sequence: int
	timestamp: str
	value: str
	name: str = ""
	sub_type: str = ""
	type: str = ""  # condition type, or the data item's type from the probe
	native_code: str = ""
	native_severity: str = ""
	qualifier: str = ""
	component: str = ""

	@property
	def unavailable(self) -> bool:
		return self.value.strip().upper() == "UNAVAILABLE" or self.element == "Unavailable"


def local(tag: str) -> str:
	return tag.rsplit("}", 1)[-1]


def upper_snake(camel: str) -> str:
	"""`PartCount` -> `PART_COUNT`, the data item type an element name stands for."""
	return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", camel).upper()


def parse_document(body: bytes):
	if len(body) > MAX_BODY:
		raise AgentError(f"the agent's answer is larger than {MAX_BODY} bytes")
	if _UNSAFE_XML.search(body):
		raise AgentError("the agent's answer declares a DOCTYPE or an entity; refused")
	try:
		root = _fromstring(body)
	except ET.ParseError as e:  # defusedxml raises the same ParseError
		raise AgentError(f"the agent's answer is not well-formed XML: {e}") from e
	if local(root.tag) == "MTConnectError":
		errors = [e for e in root.iter() if local(e.tag) == "Error"]
		code = errors[0].get("errorCode") if errors else None
		text = (errors[0].text or "").strip() if errors else ""
		raise AgentError(f"the agent answered {code or 'an error'}: {text}", code=code)
	return root


def _int(value) -> int | None:
	try:
		return int(value)
	except (TypeError, ValueError):
		return None


def parse_header(root) -> Header:
	header = next((e for e in root.iter() if local(e.tag) == "Header"), None)
	if header is None:
		raise AgentError("the agent's answer has no Header")
	return Header(
		instance_id=header.get("instanceId", ""),
		next_sequence=_int(header.get("nextSequence")),
		first_sequence=_int(header.get("firstSequence")),
		last_sequence=_int(header.get("lastSequence")),
		version=header.get("version", ""),
		creation_time=header.get("creationTime", ""),
	)


def parse_devices(body: bytes) -> tuple[Header, list[Device]]:
	root = parse_document(body)
	if local(root.tag) != "MTConnectDevices":
		raise AgentError(f"expected an MTConnectDevices document, got {local(root.tag)}")
	devices = []
	for element in root.iter():
		if local(element.tag) not in ("Device", "Agent"):
			continue
		device = Device(name=element.get("name", ""), uuid=element.get("uuid", ""))
		_collect_items(element, device, element.get("name", ""))
		devices.append(device)
	return parse_header(root), devices


def _collect_items(element, device: Device, component: str) -> None:
	for child in element:
		tag = local(child.tag)
		if tag == "DataItem" and child.get("id"):
			device.items[child.get("id")] = DataItem(
				id=child.get("id"),
				type=child.get("type", ""),
				category=child.get("category", ""),
				name=child.get("name", ""),
				sub_type=child.get("subType", ""),
				units=child.get("units", ""),
				component=component,
			)
		elif tag in ("Device", "Agent"):
			continue  # a nested device is collected on its own
		else:
			_collect_items(child, device, child.get("name") or child.get("id") or component)


def parse_streams(body: bytes, devices: dict[str, Device] | None = None) -> tuple[Header, list[Observation]]:
	"""The header and every observation, in sequence order. `devices` (by name) fills in each
	sample's and event's data item type from the probe; without it the type comes from the element
	name."""
	root = parse_document(body)
	if local(root.tag) != "MTConnectStreams":
		raise AgentError(f"expected an MTConnectStreams document, got {local(root.tag)}")
	observations = []
	for stream in root.iter():
		if local(stream.tag) != "DeviceStream":
			continue
		name, uuid = stream.get("name", ""), stream.get("uuid", "")
		known = (devices or {}).get(name)
		for component in stream:
			if local(component.tag) != "ComponentStream":
				continue
			component_name = component.get("name") or component.get("component", "")
			for group in component:
				category = CATEGORIES.get(local(group.tag))
				if not category:
					continue
				for item in group:
					observations.append(_observation(item, category, name, uuid, component_name, known))
	observations = [o for o in observations if o is not None]
	observations.sort(key=lambda o: o.sequence)
	return parse_header(root), observations


def _observation(item, category, device, uuid, component, known: Device | None):
	sequence = _int(item.get("sequence"))
	data_item_id = item.get("dataItemId", "")
	if sequence is None or not data_item_id:
		return None
	element = local(item.tag)
	probe = known.items.get(data_item_id) if known else None
	if category == "CONDITION":
		item_type = item.get("type") or (probe.type if probe else "")
	else:
		item_type = probe.type if probe else upper_snake(element)
	return Observation(
		device=device,
		device_uuid=uuid,
		data_item_id=data_item_id,
		category=category,
		element=element,
		sequence=sequence,
		timestamp=item.get("timestamp", ""),
		value=(item.text or "").strip(),
		name=item.get("name", "") or (probe.name if probe else ""),
		sub_type=item.get("subType", "") or (probe.sub_type if probe else ""),
		type=item_type,
		native_code=item.get("nativeCode", ""),
		native_severity=item.get("nativeSeverity", ""),
		qualifier=item.get("qualifier", ""),
		component=component,
	)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
	@staticmethod
	def redirect_request(req, fp, code, msg, headers, newurl):
		raise urllib.error.HTTPError(
			req.full_url, code, f"redirected to {newurl}; give the agent's own address", headers, fp
		)


class AgentClient:
	"""GET-only client for one agent. `device` limits every request to one device's path."""

	def __init__(self, url: str, *, device: str = "", timeout: float = 10, ca_file=None, opener=None):
		parts = urllib.parse.urlsplit(url or "")
		if parts.scheme not in ("http", "https") or not parts.hostname:
			raise AgentError(f"the agent URL must be http:// or https://, not {url!r}")
		self.base_url = url.rstrip("/")
		self.device = device.strip("/")
		self.timeout = timeout
		handlers: list = [_NoRedirect]
		if parts.scheme == "https" and ca_file:
			# Certificate and hostname checks stay on; a private CA is trusted through ca_file.
			context = ssl.create_default_context(cafile=ca_file)
			context.check_hostname = True
			context.verify_mode = ssl.CERT_REQUIRED
			handlers.append(urllib.request.HTTPSHandler(context=context))
		self._open = opener or urllib.request.build_opener(*handlers).open

	def url(self, request: str, params: dict | None = None) -> str:
		path = f"{self.device}/{request}" if self.device else request
		url = f"{self.base_url}/{urllib.parse.quote(path)}"
		if params:
			url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
		return url

	def get(self, request: str, params: dict | None = None) -> bytes:
		url = self.url(request, params)
		req = urllib.request.Request(url, method="GET", headers={"Accept": "application/xml"})
		try:
			with self._open(req, timeout=self.timeout) as response:
				body = response.read(MAX_BODY + 1)
		except urllib.error.HTTPError as e:
			# Agents answer some errors (OUT_OF_RANGE, NO_DEVICE) with a 4xx and an error document.
			try:
				body = e.read(MAX_BODY + 1)
			except Exception:
				body = b""
			if body.lstrip().startswith(b"<"):
				parse_document(body)
			raise AgentError(f"the agent at {url.split('?')[0]} answered {e.code}") from e
		except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
			raise AgentError(f"cannot reach the agent at {url.split('?')[0]}: {e}") from e
		return body

	def probe(self) -> tuple[Header, list[Device]]:
		return parse_devices(self.get("probe"))

	def current(self, devices=None, *, at: int | None = None) -> tuple[Header, list[Observation]]:
		return parse_streams(self.get("current", {"at": at}), devices)

	def sample(self, devices=None, *, start: int, count: int = 1000) -> tuple[Header, list[Observation]]:
		return parse_streams(self.get("sample", {"from": start, "count": count}), devices)
