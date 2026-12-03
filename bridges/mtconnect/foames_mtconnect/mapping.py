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

"""Turn MTConnect observations into FoaMES machine events.

One `DeviceMapper` per MTConnect device keeps what it has seen and emits:

- **State** from Availability, EmergencyStop, ControllerMode and Execution together:
  UNAVAILABLE availability is Unknown, a triggered emergency stop is Down, ACTIVE execution is
  Running, a manual or edit controller mode is Setup, and every other execution value is Idle.
  A site can override any execution value with `execution_states` (for example FEED_HOLD as Down).
  A State event is sent only when the derived state changes.
- **Count** from PartCount: subType GOOD is the `good` counter, BAD (and FAILED) is `scrap`, and
  ALL (or no subType) is `good` unless the device also reports a GOOD count, when it becomes
  `total`. TARGET, REMAINING and other subTypes are not production and are left out. The value is
  the machine's running total; FoaMES works out the deltas and treats a reset as zero.
- **Alarm** when a Condition becomes Fault (once per data item and native code, until it is
  Normal again), and **Message** for a Warning (unless `warnings` is "ignore") and for MESSAGE
  events. When the last fault on a device clears, the current state is sent again, because
  FoaMES marked the machine Down on the alarm.
- **Measurement** or **Count** for data items the site lists under `items`, such as spindle load
  or a feed rate. Nothing else is sent: a machine tool reports hundreds of values.

Every event id is derived from the agent's instance id, the device and the observation's
sequence number, so a replayed window, a restart or a retry is rejected by FoaMES as a duplicate.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from foames_mtconnect.agent import Device, Observation

STATES = ("Running", "Idle", "Down", "Setup", "Unknown")
EXECUTION_STATES = {
	"ACTIVE": "Running",
	"READY": "Idle",
	"WAIT": "Idle",
	"STOPPED": "Idle",
	"INTERRUPTED": "Idle",
	"FEED_HOLD": "Idle",
	"OPTIONAL_STOP": "Idle",
	"PROGRAM_STOPPED": "Idle",
	"PROGRAM_COMPLETED": "Idle",
	"PROGRAM_OPTIONAL_STOP": "Idle",
}
SETUP_MODES = ("MANUAL", "MANUAL_DATA_INPUT", "EDIT")
GOOD_SUBTYPES = ("GOOD",)
SCRAP_SUBTYPES = ("BAD", "FAILED")
TOTAL_SUBTYPES = ("ALL", "")
STATE_TYPES = ("AVAILABILITY", "EMERGENCY_STOP", "CONTROLLER_MODE", "EXECUTION")


class MappingError(ValueError):
	pass


@dataclass
class ItemRule:
	"""One extra data item to send, matched by its id, name or type (in that order)."""

	match: str
	kind: str  # "measurement" or "count"
	name: str
	scale: float = 1.0

	def matches(self, obs: Observation) -> bool:
		return self.match in (obs.data_item_id, obs.name, obs.type)


def item_rules(raw) -> list[ItemRule]:
	rules = []
	for entry in raw or []:
		if not isinstance(entry, dict) or not entry.get("match"):
			raise MappingError(f"each items entry needs a match (data item id, name or type): {entry!r}")
		kind = str(entry.get("as", "measurement")).lower()
		if kind not in ("measurement", "count"):
			raise MappingError(f"items entry {entry['match']!r}: as must be measurement or count")
		try:
			scale = float(entry.get("scale", 1))
		except (TypeError, ValueError):
			raise MappingError(f"items entry {entry['match']!r}: scale must be a number") from None
		rules.append(ItemRule(str(entry["match"]), kind, str(entry.get("name") or entry["match"]), scale))
	return rules


def event_id(instance: str, device: str, sequence: int, kind: str) -> str:
	digest = hashlib.sha256(f"{instance}|{device}|{sequence}|{kind}".encode()).hexdigest()
	return f"mtc-{digest[:32]}"


def _number(text: str) -> float | None:
	try:
		value = float(text)
	except (TypeError, ValueError):
		return None
	return value if value == value and value not in (float("inf"), float("-inf")) else None


class DeviceMapper:
	def __init__(
		self,
		machine: str,
		device: Device | None = None,
		*,
		instance: str = "",
		execution_states: dict | None = None,
		setup_modes=SETUP_MODES,
		warnings: str = "message",
		items: list[ItemRule] | None = None,
	):
		self.machine = machine
		self.instance = instance
		self.execution_states = {
			**EXECUTION_STATES,
			**{k.upper(): v for k, v in (execution_states or {}).items()},
		}
		bad = sorted({v for v in self.execution_states.values() if v not in STATES})
		if bad:
			raise MappingError(f"execution_states values must be one of {', '.join(STATES)}, not {bad}")
		self.setup_modes = tuple(m.upper() for m in setup_modes)
		if warnings not in ("message", "ignore"):
			raise MappingError("warnings must be message or ignore")
		self.warnings = warnings
		self.items = items or []
		self.reports_good = bool(
			device
			and any(i.type == "PART_COUNT" and i.sub_type.upper() == "GOOD" for i in device.items.values())
		)
		self.values: dict[str, str] = {}
		self.faults: dict[tuple[str, str], int] = {}
		self.sent_state: str | None = None

	# -- state ---------------------------------------------------------------------------------

	def derive_state(self) -> str | None:
		availability = self.values.get("AVAILABILITY")
		execution = self.values.get("EXECUTION")
		if availability == "UNAVAILABLE":
			return "Unknown"
		if self.values.get("EMERGENCY_STOP") == "TRIGGERED":
			return "Down"
		if execution is None:
			return None  # nothing yet says whether it is cutting
		if execution == "UNAVAILABLE":
			return "Unknown"
		if execution == "ACTIVE":
			return self.execution_states.get("ACTIVE", "Running")
		if self.values.get("CONTROLLER_MODE") in self.setup_modes:
			return "Setup"
		return self.execution_states.get(execution, "Unknown")

	def _state_event(self, obs: Observation, *, force: bool = False) -> list[dict]:
		state = self.derive_state()
		if state is None or (state == self.sent_state and not force):
			return []
		if self.faults and not force and state != "Unknown":
			# FoaMES holds the machine Down from the alarm; the state is sent when the faults clear.
			return []
		self.sent_state = state
		return [self._event(obs, "state", {"type": "State", "state": state})]

	# -- events --------------------------------------------------------------------------------

	def _event(self, obs: Observation, kind: str, fields: dict) -> dict:
		return {
			"machine": self.machine,
			"timestamp": obs.timestamp or None,
			"id": event_id(self.instance, obs.device_uuid or obs.device, obs.sequence, kind),
			**fields,
			"provenance": {
				"source": "mtconnect",
				"device": obs.device,
				"data_item": obs.data_item_id,
				"sequence": obs.sequence,
				"instance": self.instance,
			},
		}

	def observe(self, obs: Observation, *, emit_state: bool = True) -> list[dict]:
		"""The events one observation makes. With emit_state False the state is only remembered
		(used while reading a snapshot, whose single State event `snapshot` sends)."""
		events: list[dict] = []
		if obs.category == "CONDITION":
			return self._condition(obs)
		item_type = obs.type.upper()
		if item_type in STATE_TYPES:
			self.values[item_type] = obs.value.strip().upper()
			return self._state_event(obs) if emit_state else []
		if item_type == "PART_COUNT":
			events += self._part_count(obs)
		elif item_type == "MESSAGE" and not obs.unavailable and obs.value:
			text = f"{obs.native_code}: {obs.value}" if obs.native_code else obs.value
			events.append(self._event(obs, "message", {"type": "Message", "text": text}))
		for rule in self.items:
			if rule.matches(obs):
				value = _number(obs.value)
				if value is None:
					continue
				value *= rule.scale
				if rule.kind == "count":
					fields = {"type": "Count", "counter": rule.name, "value": value}
				else:
					fields = {"type": "Measurement", "name": rule.name, "value": value}
				events.append(self._event(obs, f"item:{rule.name}", fields))
				break
		return events

	def snapshot(self, observations: list[Observation], *, emit: bool = True) -> list[dict]:
		"""The events for a `current` snapshot: one State event (stamped with the latest state
		observation), then counts and messages, then the active faults as alarms, so the alarms
		are what FoaMES sees last. With emit False the snapshot only primes the mapper (used when
		resuming from a checkpoint, where the samples after it carry the events)."""
		conditions = [o for o in observations if o.category == "CONDITION"]
		others = [o for o in observations if o.category != "CONDITION"]
		events: list[dict] = []
		for obs in others:
			produced = self.observe(obs, emit_state=False)
			events += produced if emit else []
		latest = [o for o in others if o.type.upper() in STATE_TYPES]
		state: list[dict] = []
		if latest:
			if emit:
				state = self._state_event(max(latest, key=lambda o: o.sequence))
			else:
				self.sent_state = self.derive_state()
		for obs in conditions:
			if emit:
				events += self._condition(obs)
			elif obs.element == "Fault":
				self.faults[(obs.data_item_id, obs.native_code)] = obs.sequence
		return state + events

	def _part_count(self, obs: Observation) -> list[dict]:
		value = _number(obs.value)
		if value is None:
			return []
		sub_type = obs.sub_type.upper()
		if sub_type in GOOD_SUBTYPES:
			counter = "good"
		elif sub_type in SCRAP_SUBTYPES:
			counter = "scrap"
		elif sub_type in TOTAL_SUBTYPES:
			counter = "total" if self.reports_good else "good"
		else:
			return []
		return [self._event(obs, f"count:{counter}", {"type": "Count", "counter": counter, "value": value})]

	def _condition(self, obs: Observation) -> list[dict]:
		level = obs.element
		key = (obs.data_item_id, obs.native_code)
		if level == "Fault":
			if key in self.faults:
				return []
			self.faults[key] = obs.sequence
			label = obs.type or obs.data_item_id
			text = " ".join(p for p in (label + ":", obs.native_code, obs.value) if p).strip(": ")
			fields = {"type": "Alarm", "code": obs.native_code or label, "text": text}
			if obs.native_severity:
				fields["severity"] = obs.native_severity
			return [self._event(obs, "alarm", fields)]
		had_fault = bool(self.faults)
		if level in ("Normal", "Unavailable") and not obs.native_code:
			cleared = [k for k in self.faults if k[0] == obs.data_item_id]
		else:
			cleared = [key] if key in self.faults else []
			if level == "Warning":
				cleared = [k for k in self.faults if k == key]
		for k in cleared:
			del self.faults[k]
		events = []
		if level == "Warning" and self.warnings == "message":
			label = obs.type or obs.data_item_id
			text = " ".join(p for p in ("Warning", label + ":", obs.native_code, obs.value) if p)
			events.append(self._event(obs, "warning", {"type": "Message", "text": text.strip(": ")}))
		if had_fault and not self.faults:
			events += self._state_event(obs, force=True)
		return events
