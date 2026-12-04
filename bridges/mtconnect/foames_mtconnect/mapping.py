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
  A site can override any execution value with `execution_states` (for example FEED_HOLD as Down);
  a value that is neither listed nor overridden is Unknown. On a machine with several paths (one
  Execution per path) the machine is Running while any path is ACTIVE.
  A State event is sent only when the derived state changes.
- **Count** from PartCount: subType GOOD is the `good` counter, BAD (and FAILED) is `scrap`, and
  ALL (or no subType) is `good` unless the device also reports a GOOD count, when it becomes
  `total`. TARGET, REMAINING and other subTypes are not production and are left out. The value is
  the machine's running total; FoaMES works out the deltas and treats a reset as zero. Several
  counters of one kind (one per path) are added together, so the paths do not overwrite each other.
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
import math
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
			if not math.isfinite(scale):
				raise ValueError(scale)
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
	return value if math.isfinite(value) else None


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
		# type -> data item id -> last value, so several paths or counters do not overwrite each other
		self.values: dict[str, dict[str, str]] = {}
		self.counts: dict[str, dict[str, float]] = {}
		# The total sent per counter. Each item adds only its own increase, so a path that first
		# reports after the first snapshot, or a reset, adds no production. Until the first
		# snapshot (or a restored state) an item joins with its whole value, as the baseline.
		self.count_totals: dict[str, float] = {}
		self.counts_primed = False
		self.faults: dict[tuple[str, str], int] = {}
		self.sent_state: str | None = None

	# -- state ---------------------------------------------------------------------------------

	def _seen(self, item_type: str) -> list[str]:
		return list(self.values.get(item_type, {}).values())

	def derive_state(self) -> str | None:
		availability = self._seen("AVAILABILITY")
		if availability and all(v == "UNAVAILABLE" for v in availability):
			return "Unknown"
		if "TRIGGERED" in self._seen("EMERGENCY_STOP"):
			return "Down"
		execution = [v for v in self._seen("EXECUTION") if v != "UNAVAILABLE"]
		if not self._seen("EXECUTION"):
			return None  # nothing yet says whether it is cutting
		if not execution:
			return "Unknown"
		if "ACTIVE" in execution:
			return self.execution_states.get("ACTIVE", "Running")
		if any(mode in self.setup_modes for mode in self._seen("CONTROLLER_MODE")):
			return "Setup"
		mapped = {self.execution_states.get(v, "Unknown") for v in execution}
		# Paths that disagree: the one that most needs attention wins.
		return next((s for s in ("Down", "Setup", "Running", "Idle") if s in mapped), "Unknown")

	def _state_event(
		self,
		obs: Observation,
		*,
		force: bool = False,
		kind: str = "state",
		timestamp: str = "",
		state: str | None = None,
	) -> list[dict]:
		state = state or self.derive_state()
		if state is None or (state == self.sent_state and not force):
			return []
		if self.faults and not force and state != "Unknown":
			# FoaMES holds the machine Down from the alarm; the state is sent when the faults clear.
			return []
		self.sent_state = state
		event = self._event(obs, kind, {"type": "State", "state": state})
		if timestamp:
			event["timestamp"] = timestamp
		return [event]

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
			self.values.setdefault(item_type, {})[obs.data_item_id] = obs.value.strip().upper()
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
				if not math.isfinite(value):
					continue
				if rule.kind == "count":
					fields = {"type": "Count", "counter": rule.name, "value": value}
				else:
					fields = {"type": "Measurement", "name": rule.name, "value": value}
				events.append(self._event(obs, f"item:{rule.name}", fields))
				break
		return events

	def snapshot(
		self, observations: list[Observation], *, emit: bool = True, marker: int | None = None, at: str = ""
	) -> list[dict]:
		"""The events for a `current` snapshot: one State event, then counts and messages, then
		the active faults as alarms, so the alarms are what FoaMES sees last. With emit False the
		snapshot only primes the mapper (used when resuming from a checkpoint, where the samples
		after it carry the events).

		The State event always goes out (a fault may have cleared while the bridge could not read)
		and is stamped with the snapshot's time `at`, not the older observation's, so it can close
		downtime that an alarm opened in the meantime. Its id includes `marker` (the snapshot's
		next sequence): a retry of the same snapshot is a duplicate, a later snapshot is not."""
		conditions = [o for o in observations if o.category == "CONDITION"]
		others = [o for o in observations if o.category != "CONDITION"]
		events: list[dict] = []
		for obs in others:
			produced = self.observe(obs, emit_state=False)
			events += produced if emit else []
		events = _final_counts(events)
		self.counts_primed = True
		latest = [o for o in others if o.type.upper() in STATE_TYPES]
		state: list[dict] = []
		if latest:
			if emit:
				kind = "state" if marker is None else f"state@{marker}"
				newest = max(latest, key=lambda o: o.sequence)
				# An active fault keeps the machine Down even if its Alarm is a duplicate FoaMES
				# already holds (sent before a gap): the clear later sends the real state.
				faulted = any(o.element == "Fault" for o in conditions)
				state = self._state_event(
					newest, force=True, kind=kind, timestamp=at, state="Down" if faulted else None
				)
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
		per_item = self.counts.setdefault(counter, {})
		previous = per_item.get(obs.data_item_id)
		if previous is None:
			added = 0.0 if self.counts_primed else value
		else:
			added = max(value - previous, 0.0)
		per_item[obs.data_item_id] = value
		total = self.count_totals[counter] = self.count_totals.get(counter, 0.0) + added
		return [self._event(obs, f"count:{counter}", {"type": "Count", "counter": counter, "value": total})]

	def count_state(self) -> dict:
		"""What the checkpoint keeps so a new mapper carries the counters on without a jump."""
		return {"totals": dict(self.count_totals), "items": {c: dict(v) for c, v in self.counts.items()}}

	def restore_counts(self, state: dict) -> None:
		self.count_totals = {str(c): float(v) for c, v in (state.get("totals") or {}).items()}
		self.counts = {
			str(c): {str(i): float(v) for i, v in items.items()}
			for c, items in (state.get("items") or {}).items()
		}
		self.counts_primed = True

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


def _final_counts(events: list[dict]) -> list[dict]:
	"""Keep one reading per counter, the last and complete total. A counter summed across paths
	would otherwise send a partial sum first (path 1 alone), and the full sum after it would look
	like new production."""
	last = {e["counter"]: i for i, e in enumerate(events) if e.get("type") == "Count"}
	return [e for i, e in enumerate(events) if e.get("type") != "Count" or last[e["counter"]] == i]
