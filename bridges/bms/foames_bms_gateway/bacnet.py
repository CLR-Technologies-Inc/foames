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

"""A read-only BACnet/IP client: the ReadProperty service, nothing else. Standard library only.

Written from the public structure of the protocol (ANSI/ASHRAE Standard 135, BACnet/IP Annex J):
a BVLC header, an NPDU and a confirmed-request APDU carrying ReadProperty, answered by a Complex-ACK
whose value is application-tagged. No vendor code or SDK is used. The client sends no write service
(WriteProperty, WritePropertyMultiple, a priority-array relinquish or any device command); the
only service choice it can put on the wire is READ_PROPERTY, and a test checks that.

Devices on the same IP subnet, or reached through a BACnet/IP router at a known address, are read
directly by IP and port. A device behind a router on another BACnet network takes that network
number and its MAC address (DNET/DADR).
"""

from __future__ import annotations

import ipaddress
import itertools
import socket
import struct
from dataclasses import dataclass

PORT = 47808
BVLC_TYPE = 0x81
ORIGINAL_UNICAST = 0x0A
FORWARDED_NPDU = 0x04
NPDU_VERSION = 0x01

CONFIRMED_REQUEST = 0
COMPLEX_ACK = 3
ERROR_PDU = 5
REJECT_PDU = 6
ABORT_PDU = 7
READ_PROPERTY = 12
# The service choices this client may send. Writes are not among them, on purpose.
ALLOWED_SERVICES = frozenset({READ_PROPERTY})

OBJECT_TYPES = {
	"analog-input": 0,
	"analog-output": 1,
	"analog-value": 2,
	"binary-input": 3,
	"binary-output": 4,
	"binary-value": 5,
	"device": 8,
	"multi-state-input": 13,
	"multi-state-output": 14,
	"multi-state-value": 19,
	"accumulator": 23,
	"pulse-converter": 24,
	"large-analog-value": 46,
	"integer-value": 45,
	"positive-integer-value": 48,
}
PROPERTIES = {"present-value": 85, "status-flags": 111, "units": 117, "object-name": 77, "reliability": 103}
STATUS_FLAGS = ("in-alarm", "fault", "overridden", "out-of-service")


class BACnetError(RuntimeError):
	pass


class _Reader:
	"""A checked cursor over one BACnet datagram."""

	def __init__(self, data: bytes):
		self.data = data
		self.at = 0

	@property
	def remaining(self) -> int:
		return len(self.data) - self.at

	def take(self, length: int, field: str) -> bytes:
		if length < 0 or length > self.remaining:
			raise BACnetError(f"truncated {field}")
		start = self.at
		self.at += length
		return self.data[start : self.at]

	def byte(self, field: str) -> int:
		return self.take(1, field)[0]

	def unsigned(self, length: int, field: str) -> int:
		return int.from_bytes(self.take(length, field), "big")


@dataclass(frozen=True)
class _Tag:
	number: int
	context: bool
	length: int
	opening: bool = False
	closing: bool = False


def object_type_number(value) -> int:
	if isinstance(value, int):
		return value
	text = str(value).strip().lower().replace("_", "-").replace(" ", "-")
	if text.isdigit():
		return int(text)
	if text not in OBJECT_TYPES:
		raise BACnetError(f"unknown object type {value!r}")
	return OBJECT_TYPES[text]


def property_number(value) -> int:
	if isinstance(value, int):
		return value
	text = str(value).strip().lower().replace("_", "-").replace(" ", "-")
	if text.isdigit():
		return int(text)
	if text not in PROPERTIES:
		raise BACnetError(f"unknown property {value!r}")
	return PROPERTIES[text]


# Encoding


def _context_unsigned(tag: int, value: int) -> bytes:
	if value < 0:
		raise BACnetError("an unsigned value cannot be negative")
	length = max(1, (value.bit_length() + 7) // 8)
	if length > 4:
		raise BACnetError("value too large")
	return bytes([(tag << 4) | 0x08 | length]) + value.to_bytes(length, "big")


def object_identifier(object_type: int, instance: int) -> int:
	if not 0 <= object_type < 1024:
		raise BACnetError("object type must be 0 to 1023")
	if not 0 <= instance < 0x400000:
		raise BACnetError("instance must be 0 to 4194303")
	return (object_type << 22) | instance


def read_property_apdu(invoke_id: int, object_type: int, instance: int, prop: int, index=None) -> bytes:
	service = READ_PROPERTY
	if service not in ALLOWED_SERVICES:
		raise BACnetError("this client only reads")
	apdu = bytes(
		[
			(CONFIRMED_REQUEST << 4) | 0x02,  # segmented response accepted
			0x05,  # max segments unspecified, max APDU 1476 octets
			invoke_id & 0xFF,
			service,
		]
	)
	apdu += bytes([0x0C]) + struct.pack(">I", object_identifier(object_type, instance))
	apdu += _context_unsigned(1, prop)
	if index is not None:
		apdu += _context_unsigned(2, int(index))
	return apdu


def npdu(expecting_reply: bool = True, dnet: int | None = None, dadr: bytes | None = None) -> bytes:
	control = 0x04 if expecting_reply else 0x00
	if dnet is None:
		return bytes([NPDU_VERSION, control])
	dadr = dadr or b""
	return (
		bytes([NPDU_VERSION, control | 0x20])
		+ struct.pack(">H", dnet)
		+ bytes([len(dadr)])
		+ dadr
		+ bytes([0xFF])  # hop count
	)


def bvlc(payload: bytes) -> bytes:
	return bytes([BVLC_TYPE, ORIGINAL_UNICAST]) + struct.pack(">H", len(payload) + 4) + payload


def read_property_request(
	invoke_id: int, object_type: int, instance: int, prop: int, index=None, dnet=None, dadr=None
) -> bytes:
	return bvlc(npdu(True, dnet, dadr) + read_property_apdu(invoke_id, object_type, instance, prop, index))


# Decoding


def _tag(reader: _Reader) -> _Tag:
	"""Read one complete tag header, including extended tag numbers and lengths."""
	first = reader.byte("tag")
	number = first >> 4
	if number == 0x0F:
		number = reader.byte("extended tag number")
	context = bool(first & 0x08)
	lvt = first & 0x07
	if context and lvt in (6, 7):
		return _Tag(number, context, 0, opening=lvt == 6, closing=lvt == 7)
	if lvt == 5:  # extended length
		length = reader.byte("extended tag length")
		if length == 254:
			length = reader.unsigned(2, "two-octet tag length")
		elif length == 255:
			length = reader.unsigned(4, "four-octet tag length")
		lvt = length
	return _Tag(number, context, lvt)


def decode_application(reader: _Reader):
	"""Read one application-tagged value from the datagram cursor."""
	tag = _tag(reader)
	if tag.context:
		raise BACnetError("expected an application tag")
	if tag.number == 1:  # Boolean: the value is in the tag itself
		if tag.length not in (0, 1):
			raise BACnetError("malformed Boolean value")
		return bool(tag.length)
	body = reader.take(tag.length, "application value")
	if tag.number == 0:
		if body:
			raise BACnetError("malformed Null value")
		return None
	if tag.number in (2, 9):  # Unsigned, Enumerated
		return int.from_bytes(body, "big")
	if tag.number == 3:  # Signed
		return int.from_bytes(body, "big", signed=True)
	if tag.number == 4:
		if len(body) != 4:
			raise BACnetError("malformed Real value")
		return struct.unpack(">f", body)[0]
	if tag.number == 5:
		if len(body) != 8:
			raise BACnetError("malformed Double value")
		return struct.unpack(">d", body)[0]
	if tag.number == 6:
		return body.hex()
	if tag.number == 7:  # CharacterString; 0 is UTF-8 (ANSI X3.4 compatible)
		charset = body[0] if body else 0
		text = body[1:]
		return text.decode("utf-8", "replace") if charset == 0 else text.decode("latin-1")
	if tag.number == 8:  # BitString: first octet is the unused bit count
		if not body:
			raise BACnetError("malformed BitString value")
		unused = body[0]
		if unused > 7 or unused > (len(body) - 1) * 8:
			raise BACnetError("malformed BitString unused-bit count")
		bits = []  # skipcq: TYP-068
		for octet in body[1:]:
			bits.extend(bool(octet & (0x80 >> i)) for i in range(8))
		return bits[: len(bits) - unused] if unused else bits
	if tag.number == 12:
		if len(body) != 4:
			raise BACnetError("malformed object identifier")
		raw = int.from_bytes(body, "big")
		return {"type": raw >> 22, "instance": raw & 0x3FFFFF}
	return body.hex()


def _skip_npdu(reader: _Reader) -> bool:
	"""Consume the NPDU header and report whether it carries a network-layer message."""
	if reader.byte("NPDU version") != NPDU_VERSION:
		raise BACnetError("not a BACnet NPDU")
	control = reader.byte("NPDU control")
	if control & 0x20:  # destination specifier
		reader.take(2, "NPDU destination network")
		dlen = reader.byte("NPDU destination length")
		reader.take(dlen, "NPDU destination address")
	if control & 0x08:  # source specifier
		reader.take(2, "NPDU source network")
		slen = reader.byte("NPDU source length")
		reader.take(slen, "NPDU source address")
	if control & 0x20:
		reader.byte("NPDU hop count")
	return bool(control & 0x80)


@dataclass
class Answer:
	invoke_id: int
	kind: str  # "ack", "error", "reject", "abort", "other"
	value: object = None
	detail: str = ""


def parse_response(data: bytes) -> Answer | None:
	"""Read one BVLC datagram. Returns None for anything that is not an answer to a request."""
	if not data or data[0] != BVLC_TYPE:
		return None
	reader = _Reader(data)
	reader.byte("BVLC type")
	function = reader.byte("BVLC function")
	declared_length = reader.unsigned(2, "BVLC length")
	if declared_length != len(data):
		raise BACnetError("BVLC length does not match datagram")
	if function == FORWARDED_NPDU:
		reader.take(6, "forwarded NPDU source address and port")
	elif function != ORIGINAL_UNICAST:
		return None
	network_message = _skip_npdu(reader)
	if network_message:
		return None
	first = reader.byte("APDU header")
	pdu_type = first >> 4
	if pdu_type == COMPLEX_ACK:
		invoke_id = reader.byte("Complex-ACK invoke ID")
		if first & 0x08:
			raise BACnetError("segmented answers are not supported; read a smaller property")
		service = reader.byte("Complex-ACK service")
		if service != READ_PROPERTY:
			return Answer(invoke_id, "other")
		return Answer(invoke_id, "ack", _read_property_ack(reader))
	if pdu_type == ERROR_PDU:
		invoke_id = reader.byte("Error invoke ID")
		reader.byte("Error service")
		klass = decode_application(reader)
		code = decode_application(reader)
		if reader.remaining:
			raise BACnetError("trailing data in Error APDU")
		return Answer(invoke_id, "error", detail=f"error class {klass}, code {code}")
	if pdu_type == REJECT_PDU:
		invoke_id = reader.byte("Reject invoke ID")
		reason = reader.byte("Reject reason")
		if reader.remaining:
			raise BACnetError("trailing data in Reject APDU")
		return Answer(invoke_id, "reject", detail=f"reject reason {reason}")
	if pdu_type == ABORT_PDU:
		invoke_id = reader.byte("Abort invoke ID")
		reason = reader.byte("Abort reason")
		if reader.remaining:
			raise BACnetError("trailing data in Abort APDU")
		return Answer(invoke_id, "abort", detail=f"abort reason {reason}")
	return None


def _read_property_ack(reader: _Reader):
	# [0] object identifier, [1] property identifier, optional [2] array index, then [3] { value }
	while True:
		if not reader.remaining:
			raise BACnetError("ReadProperty answer carries no value")
		tag = _tag(reader)
		if tag.opening:
			if tag.number != 3:
				raise BACnetError("malformed ReadProperty value opening tag")
			break
		if tag.closing or not tag.context:
			raise BACnetError("malformed ReadProperty answer")
		reader.take(tag.length, "ReadProperty context value")
	values = []
	while True:
		if not reader.remaining:
			raise BACnetError("ReadProperty answer has no closing tag")
		if reader.data[reader.at] & 0x0F == 0x0F:
			closing = _tag(reader)
			if not closing.closing or closing.number != 3:
				raise BACnetError("malformed ReadProperty value closing tag")
			break
		values.append(decode_application(reader))
	if reader.remaining:
		raise BACnetError("trailing data in ReadProperty answer")
	return values[0] if len(values) == 1 else values


# Transport


def _any_interface(ip: str) -> bool:
	"""True for an empty address or an unspecified one (0.0.0.0, ::)."""
	if not ip:
		return True
	try:
		return ipaddress.ip_address(ip).is_unspecified
	except ValueError:
		return False


def _expected_peers(host: str, port: int) -> frozenset[tuple[str, int]]:
	"""Resolve the configured IPv4 endpoint once for source validation of its replies."""
	try:
		answers = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_DGRAM)
	except OSError as e:
		raise BACnetError(f"cannot resolve BACnet device {host}:{port}") from e
	peers = frozenset((str(ipaddress.ip_address(answer[4][0])), int(answer[4][1])) for answer in answers)
	if not peers:
		raise BACnetError(f"cannot resolve BACnet device {host}:{port}")
	return peers


def _received_peer(addr) -> tuple[str, int] | None:
	if not isinstance(addr, tuple) or len(addr) < 2:
		return None
	try:
		return str(ipaddress.ip_address(addr[0])), int(addr[1])
	except (TypeError, ValueError):
		return None


class Client:
	"""Reads properties from BACnet/IP devices over UDP. `transport` is a socket-like object with
	sendto, recvfrom and settimeout (a real UDP socket by default); tests pass a stand-in.

	By default the socket is not bound: the first sendto picks an ephemeral port on the interface
	that routes to the device, and devices answer ReadProperty to that address. Pass
	`local_address=(ip, port)` only to answer from a specific interface; it never listens on all."""

	def __init__(self, timeout: float = 3.0, retries: int = 2, local_address=None, transport=None):
		self.timeout = timeout
		self.retries = max(int(retries), 0)
		if transport is None:
			transport = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
			if local_address:
				ip, port = local_address
				if _any_interface(ip):
					raise BACnetError("local_address must name one interface, not all of them")
				transport.bind((ip, int(port)))
		self.transport = transport
		self.transport.settimeout(timeout)
		self._ids = itertools.cycle(range(256))

	def close(self):
		try:
			self.transport.close()
		except Exception:
			pass

	def read_property(
		self,
		host: str,
		object_type,
		instance: int,
		prop="present-value",
		*,
		port: int = PORT,
		index=None,
		dnet=None,
		dadr=None,
	):
		port = int(port)
		expected_peers = _expected_peers(host, port)
		invoke_id = next(self._ids)  # skipcq: PTC-W0063 -- itertools.cycle is unbounded
		request = read_property_request(
			invoke_id,
			object_type_number(object_type),
			int(instance),
			property_number(prop),
			index,
			dnet,
			dadr,
		)
		for attempt in range(self.retries + 1):
			self.transport.sendto(request, (host, port))
			try:
				answer = self._await(invoke_id, expected_peers)
			except TimeoutError:
				if attempt >= self.retries:
					raise BACnetError(f"no answer from {host}:{port}")
				continue
			if answer.kind == "ack":
				return answer.value
			raise BACnetError(f"{host}:{port} answered {answer.kind}: {answer.detail}")
		raise BACnetError(f"no answer from {host}:{port}")

	def _await(self, invoke_id: int, expected_peers: frozenset[tuple[str, int]]) -> Answer:
		while True:
			try:
				data, addr = self.transport.recvfrom(1500)
			except TimeoutError as e:
				raise TimeoutError from e
			if _received_peer(addr) not in expected_peers:
				continue
			answer = parse_response(data)
			if answer is not None and answer.invoke_id == invoke_id:
				return answer


def quality_from_flags(flags) -> str:
	"""Status flags (in-alarm, fault, overridden, out-of-service) as a reading quality."""
	if not isinstance(flags, list) or len(flags) < 4:
		return "Good"
	if flags[1]:
		return "Bad"
	if flags[2] or flags[3]:
		return "Uncertain"
	return "Good"
