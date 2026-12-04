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

"""Turn snapshots of the simulator's PLC variables into FoaMES machine events. Standard library only.

The Open Industry Project simulator publishes the program running in its PLC panel by variable
name: `Main.GoodOut` is the OPC UA node `ns=1;s=Main.GoodOut` and the MQTT topic
`<prefix>/tags/Main/GoodOut`. A tag map says what each variable becomes in FoaMES:

	{"tag": "Main.LineState", "machine": "oip-conveyor-1", "type": "State", "states": {"0": "Idle", "1": "Running", "2": "Down"}}
	{"tag": "Main.GoodOut", "machine": "oip-conveyor-1", "type": "Count", "counter": "good"}
	{"tag": "Main.LastGap", "machine": "oip-conveyor-1", "name": "box_gap_s", "scale": 0.001, "sample_on": "Main.GapSeq"}
	{"tag": "Main.JamAlarm", "machine": "oip-conveyor-1", "type": "Alarm", "text": "Conveyor jam"}

Rules, which follow the FoaMES invariants:

- Nothing is sent while the simulation is not running. While it is stopped the OPC UA server reads
  every variable as BadOutOfService and the MQTT publisher says `stopped`; a stopped simulator is
  not a stopped line, so no Down is inferred. Each State entry instead gets one `Unknown` when the
  simulation leaves the running state (set `"on_stop": null` in the config to send nothing).
- A Count carries the program's running total; FoaMES computes the delta. A total that goes down
  (the simulator restarts its counts on Play) is sent as it is and FoaMES counts it as zero; the
  bridge reports it so nobody mistakes it for production.
- A State comes only from a recorded value and a `states` map; a value not in the map is skipped
  and reported, never guessed.
- A value is sent when it changes. A Measurement taken once per item, which may repeat exactly,
  names a `sample_on` tag that changes with every item (a sequence number); it is then sent when
  that tag changes. It is sent one snapshot later, with the value read alongside the change, or the
  value that came after it when only the value moved. The pair is right in either order when
  three things hold: items are at least two polls apart, each value arrives within one poll of its
  sequence change, and the next item's value does not arrive while this item's sample is still
  held (that is, before the poll after this item's sequence change). Outside those limits a late
  or early value cannot be told from an exact repeat, so an item can carry its neighbour's value;
  poll faster than the source publishes.
- An Alarm is sent when its tag turns true (or non-zero), not while it stays so or when it clears.
- Every event has an id built from the source name, the tag map entry and the snapshot time, so a
  replayed capture or a retried post never stores a value twice.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

EVENT_TYPES = ("Measurement", "Count", "State", "Alarm", "Message")
MACHINE_STATES = ("Unknown", "Running", "Idle", "Down", "Setup")
RUNNING, STOPPED, OFFLINE = "running", "stopped", "offline"
SIM_STATUSES = (RUNNING, STOPPED, OFFLINE)

# A watch-table name as the simulator publishes it: identifiers joined by dots, with array indexes.
_TAG = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*|\[-?\d+(?:,-?\d+)*\])*$")
_SOURCE_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")


class MappingError(ValueError):
	pass


@dataclass
class Snapshot:
	"""What the simulator showed at one moment: its run status and the values read.

	`values` maps a tag to its value, or to None when the read was not good (BadOutOfService,
	BadWaitingForInitialData, missing)."""

	time: datetime
	status: str
	values: dict = field(default_factory=dict)


@dataclass
class TagMapping:
	tag: str
	machine: str
	type: str = "Measurement"
	name: str | None = None
	counter: str | None = None
	states: dict = field(default_factory=dict)
	text: str | None = None
	scale: float = 1.0
	offset: float = 0.0
	sample_on: str | None = None
	machine_code: str | None = None
	unit: str | None = None

	@classmethod
	def from_dict(cls, raw: dict) -> TagMapping:
		if not isinstance(raw, dict):
			raise MappingError(f"a tag map entry must be an object, not {raw!r}")
		unknown = set(raw) - set(cls.__dataclass_fields__)
		if unknown:
			raise MappingError(f"tag map entry {raw.get('tag')!r}: unknown keys {', '.join(sorted(unknown))}")
		entry = dict(raw)
		mapping = cls(tag=entry.pop("tag", None), machine=entry.pop("machine", None), **entry)
		mapping.validate()
		return mapping

	def validate(self):
		where = f"tag map entry {self.tag!r}"
		if not isinstance(self.tag, str) or len(self.tag) > 200 or not _TAG.match(self.tag):
			raise MappingError(f"{where}: tag must be a PLC variable name such as Main.GoodOut")
		if not self.machine or not isinstance(self.machine, str):
			raise MappingError(f"{where} needs a machine (the FoaMES Machine's Source ID)")
		if self.type not in EVENT_TYPES:
			raise MappingError(f"{where}: type must be one of {', '.join(EVENT_TYPES)}")
		if self.type == "Count" and not self.counter:
			raise MappingError(f"{where}: a Count needs a counter name, such as good or scrap")
		if self.type == "State":
			if not isinstance(self.states, dict) or not self.states:
				raise MappingError(f"{where}: a State needs a states map of value -> state")
			bad = sorted({str(v) for v in self.states.values() if v not in MACHINE_STATES})
			if bad:
				raise MappingError(
					f"{where}: states must map to {', '.join(MACHINE_STATES)}, not {', '.join(bad)}"
				)
			self.states = {state_key(k): v for k, v in self.states.items()}
		if self.sample_on is not None:
			if self.type != "Measurement":
				raise MappingError(f"{where}: only a Measurement can be sampled on another tag")
			if (
				not isinstance(self.sample_on, str)
				or len(self.sample_on) > 200
				or not _TAG.match(self.sample_on)
			):
				raise MappingError(f"{where}: sample_on must be a PLC variable name")
		for number in ("scale", "offset"):
			value = getattr(self, number)
			if isinstance(value, bool) or not isinstance(value, int | float):
				raise MappingError(f"{where}: {number} must be a number")
			setattr(self, number, float(value))

	@property
	def measurement_name(self) -> str:
		return self.name or self.tag.split(".")[-1]

	@property
	def code(self) -> str:
		"""The FoaMES Machine's name (its Code), for the node map and the topology report."""
		return self.machine_code or self.machine

	@property
	def key(self) -> str:
		"""A short, stable id for this entry: what it reads and what it becomes."""
		parts = [self.tag, self.machine, self.type, self.name or "", self.counter or "", self.sample_on or ""]
		return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:16]


def load_tag_map(entries) -> list[TagMapping]:
	mappings = [TagMapping.from_dict(e) for e in entries or []]
	if not mappings:
		raise MappingError("the tag map is empty")
	seen = set()
	for m in mappings:
		if m.key in seen:
			raise MappingError(f"tag map entry {m.tag!r} is listed twice")
		seen.add(m.key)
	return mappings


def check_source_name(name: str) -> str:
	if not isinstance(name, str) or not _SOURCE_NAME.match(name):
		raise MappingError(
			f"source name {name!r} must be 1-40 letters, digits, '.', '_' or '-' (it is part of every event id)"
		)
	return name


def tags_read(mappings) -> list[str]:
	"""Every tag the bridge needs, in a stable order."""
	tags = []
	for m in mappings:
		for tag in (m.tag, m.sample_on):
			if tag and tag not in tags:
				tags.append(tag)
	return tags


class Mapper:
	"""events(snapshot) -> the FoaMES events it gives; `notes` collects what was skipped and why.

	It remembers the last value sent for each entry, so a value is sent once when it changes."""

	def __init__(self, source_name: str, mappings, *, on_stop: str | None = "Unknown"):
		self.source_name = check_source_name(source_name)
		self.mappings = list(mappings)
		if on_stop is not None and on_stop not in MACHINE_STATES:
			raise MappingError(f"on_stop must be one of {', '.join(MACHINE_STATES)} or null")
		self.on_stop = on_stop
		self.notes: list[str] = []
		self._sent: dict[str, object] = {}
		self._trigger: dict[str, object] = {}
		self._pending: dict[str, tuple] = {}
		self._last_count: dict[str, float] = {}
		self._status: str | None = None

	def events(self, snapshot: Snapshot) -> list[dict]:
		if snapshot.status not in SIM_STATUSES:
			raise MappingError(f"unknown simulator status {snapshot.status!r}")
		out: list[dict] = []
		if snapshot.status != RUNNING:
			out.extend(self.flush())
			if self._status == RUNNING and self.on_stop:
				for m in self.mappings:
					if m.type == "State":
						out.append(
							self._event(m, snapshot.time, {"state": self.on_stop}, sim=snapshot.status)
						)
			if self._status != snapshot.status:
				self.notes.append(f"{_iso(snapshot.time)}: simulator {snapshot.status}, nothing sent")
			self._status = snapshot.status
			# Forget what was sent, so the first good values after Play are sent again.
			self._sent.clear()
			self._trigger.clear()
			self._pending.clear()
			return out
		self._status = RUNNING
		for m in self.mappings:
			if m.sample_on:
				event = self._sampled(m, snapshot)
			else:
				event = self._changed(m, snapshot)
			if event is not None:
				out.append(event)
		return out

	def _changed(self, m: TagMapping, snapshot: Snapshot) -> dict | None:
		if m.tag not in snapshot.values:
			return None
		value = snapshot.values[m.tag]
		if value is None:
			# Not good now: send it again once it is. An alarm keeps its last good state, so a bad
			# read between two true reads is not a new alarm.
			if m.type != "Alarm":
				self._sent.pop(m.key, None)
			return None
		previous = self._sent.get(m.key, _NOTHING)
		if previous is not _NOTHING and _same(previous, value):
			return None
		body = self._body(m, value, previous, snapshot.time)
		self._sent[m.key] = value
		return None if body is None else self._event(m, snapshot.time, body)

	def _sampled(self, m: TagMapping, snapshot: Snapshot) -> dict | None:
		trigger = snapshot.values.get(m.sample_on)
		previous = self._trigger.get(m.key, _NOTHING)
		moved = trigger is not None and previous is not _NOTHING and not _same(previous, trigger)
		value = snapshot.values.get(m.tag)
		event = None
		if m.key in self._pending:
			# The item was counted one snapshot ago. Take the value read with that count, unless the
			# value has changed since while the count is read and has not: then the value arrived late.
			# An unreadable count confirms nothing, so the held value stands.
			held, held_time = self._pending.pop(m.key)
			confirmed = trigger is not None and not moved
			if confirmed and value is not None and (held is None or not _same(held, value)):
				held = value
			event = self._sample_event(m, held, held_time)
		if trigger is not None:
			self._trigger[m.key] = trigger
		# The first count seen after start is where counting starts, not a new item.
		if moved:
			self._pending[m.key] = (value, snapshot.time)
		return event

	def flush(self) -> list[dict]:
		"""Events still held for a sampled Measurement, at the end of a capture or a run."""
		out = []
		for m in self.mappings:
			if m.key in self._pending:
				held, held_time = self._pending.pop(m.key)
				event = self._sample_event(m, held, held_time)
				if event is not None:
					out.append(event)
		return out

	def _sample_event(self, m: TagMapping, value, when) -> dict | None:
		if value is None:
			self._skip(m, when, "no good value when its sample tag changed")
			return None
		body = self._body(m, value, _NOTHING, when)
		return None if body is None else self._event(m, when, body)

	def _body(self, m: TagMapping, value, previous, when) -> dict | None:
		if m.type in ("Measurement", "Count"):
			number = _number(value)
			if number is None:
				self._skip(m, when, f"not a number ({value!r})")
				return None
			number = round(number * m.scale + m.offset, 9)
			if not math.isfinite(number):
				self._skip(m, when, f"{value!r} scaled is not a finite number")
				return None
			if m.type == "Measurement":
				return {"name": m.measurement_name, "value": number}
			old = self._last_count.get(m.key)
			if old is not None and number < old:
				self.notes.append(
					f"{_iso(when)}: {m.tag} went down from {old:g} to {number:g}; FoaMES counts that "
					"as zero, not as production (the simulator restarts its counts on Play)"
				)
			self._last_count[m.key] = number
			return {"counter": m.counter, "value": number}
		if m.type == "State":
			state = m.states.get(state_key(value))
			if not state:
				self._skip(m, when, f"state value {value!r} is not in the states map")
				return None
			return {"state": state}
		if m.type == "Alarm":
			raised = bool(_number(value)) if _number(value) is not None else bool(value)
			was = previous is not _NOTHING and (
				bool(_number(previous)) if _number(previous) is not None else bool(previous)
			)
			if not raised or was:
				return None
			return {"value": 1, "text": m.text or m.tag}
		return {"text": value if isinstance(value, str) else _text(value)}

	def _event(self, m: TagMapping, when: datetime, body: dict, sim: str = RUNNING) -> dict:
		micros = int(when.timestamp() * 1_000_000)
		provenance = {"system": "open-industry-project", "source": self.source_name, "tag": m.tag}
		if sim != RUNNING:
			provenance["simulator"] = sim
		if m.unit:
			provenance["units"] = m.unit
		suffix = ":stop" if sim != RUNNING else ""
		return {
			"machine": m.machine,
			"type": m.type,
			"timestamp": _iso(when),
			"id": f"oip:{self.source_name}:{m.key}:{micros}{suffix}",
			"provenance": provenance,
			**body,
		}

	def _skip(self, m, when, reason):
		self.notes.append(f"{_iso(when)}: {m.tag}: {reason}")


_NOTHING = object()


def state_key(value) -> str:
	"""Map keys and values compare as text, with 1, 1.0, "1" and True all the same key."""
	if isinstance(value, bool):
		return "1" if value else "0"
	if isinstance(value, float) and value.is_integer():
		return str(int(value))
	text = str(value).strip()
	if text.lower() in ("true", "false"):
		return "1" if text.lower() == "true" else "0"
	try:
		number = float(text)
	except ValueError:
		return text
	return str(int(number)) if number.is_integer() else text


def _number(value) -> float | None:
	if isinstance(value, bool):
		return 1.0 if value else 0.0
	if isinstance(value, int | float):
		return float(value)
	return None


def _same(a, b) -> bool:
	na, nb = _number(a), _number(b)
	if na is not None and nb is not None:
		return math.isclose(na, nb, rel_tol=1e-12, abs_tol=1e-12)
	return a == b


def _text(value) -> str:
	if isinstance(value, bool):
		return "true" if value else "false"
	if isinstance(value, float) and value.is_integer():
		return str(int(value))
	return str(value)


def _iso(when: datetime) -> str:
	if when.tzinfo is None:
		when = when.replace(tzinfo=timezone.utc)
	return when.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
