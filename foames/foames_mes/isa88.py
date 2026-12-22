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


"""ISA-88 batch procedural states, their commands, and how FoaMES reads them from a controller.

ANSI/ISA-88.00.01-2010 (IEC 61512-1) describes a procedural element (procedure, unit procedure,
operation, phase) by a state and the commands that move it between states. This module holds that
state model in FoaMES's own words, the transitions FoaMES accepts, and three conversions:

- a phase state to the FoaMES machine state, so a phase that a batch controller publishes over
  OPC UA drives OEE and the floor view like any machine state;
- the `state_map` text a Machine Node Map row needs for an OPC UA node that holds the state as a
  number (`CurrentState/Id` or a PLC integer) or as a name;
- a run of phase state changes to process-mining events, one case per batch, so a batch log can be
  exported as OCEL or XES.

The state numbers are those of the FoaMES ISA-88 OPC UA information model
(docs/opcua/FoaMES.ISA88.NodeSet2.xml, built by foames.foames_mes.isa88_nodeset).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
	from foames.foames_process_mining.eventlog import Event

# Procedural element states, numbered as the information model's StateNumber properties.
STATES: dict[str, int] = {
	"Idle": 1,
	"Running": 2,
	"Complete": 3,
	"Pausing": 4,
	"Paused": 5,
	"Holding": 6,
	"Held": 7,
	"Restarting": 8,
	"Stopping": 9,
	"Stopped": 10,
	"Aborting": 11,
	"Aborted": 12,
}
INITIAL_STATE = "Idle"
FINAL_STATES = frozenset({"Complete", "Stopped", "Aborted"})
# Transient states end by themselves when the equipment finishes the action they name.
TRANSIENT_STATES = {
	"Pausing": "Paused",
	"Holding": "Held",
	"Restarting": "Running",
	"Stopping": "Stopped",
	"Aborting": "Aborted",
}

COMMANDS = ("Start", "Pause", "Resume", "Hold", "Restart", "Stop", "Abort", "Reset")

# (from state, command) -> to state. A command not listed for a state is refused in that state.
COMMAND_TRANSITIONS: dict[tuple[str, str], str] = {
	("Idle", "Start"): "Running",
	("Running", "Pause"): "Pausing",
	("Paused", "Resume"): "Running",
	**{(state, "Hold"): "Holding" for state in ("Running", "Pausing", "Paused", "Restarting")},
	("Held", "Restart"): "Restarting",
	**{
		(state, "Stop"): "Stopping"
		for state in ("Running", "Pausing", "Paused", "Holding", "Held", "Restarting")
	},
	**{
		(state, "Abort"): "Aborting"
		for state in ("Running", "Pausing", "Paused", "Holding", "Held", "Restarting", "Stopping")
	},
	**{(state, "Reset"): "Idle" for state in ("Complete", "Stopped", "Aborted")},
}
# Transitions with no command: the equipment completes the phase or a transient state.
AUTOMATIC_TRANSITIONS: dict[str, str] = {"Running": "Complete", **TRANSIENT_STATES}

# Phase state -> FoaMES machine state. A phase that is executing (or about to) counts as running; a
# phase waiting at a pause point or ready for the next batch counts as idle; a hold, a stop or an
# abort takes the unit out of production and counts as down, so OEE charges it to availability.
MACHINE_STATE: dict[str, str] = {
	"Idle": "Idle",
	"Running": "Running",
	"Complete": "Idle",
	"Pausing": "Running",
	"Paused": "Idle",
	"Holding": "Down",
	"Held": "Down",
	"Restarting": "Running",
	"Stopping": "Down",
	"Stopped": "Down",
	"Aborting": "Down",
	"Aborted": "Down",
}


class TransitionError(ValueError):
	"""A command or a state change the ISA-88 state model does not allow."""


def normalise_state(value) -> str:
	"""A state given as its name (any case) or its number, as the state's name."""
	if isinstance(value, bool):
		raise TransitionError(f"{value!r} is not an ISA-88 state")
	if isinstance(value, int | float):
		for name, number in STATES.items():
			if number == value:
				return name
		raise TransitionError(f"{value!r} is not an ISA-88 state number")
	text = str(value or "").strip()
	if text.isdigit():
		return normalise_state(int(text))
	for name in STATES:
		if name.lower() == text.lower():
			return name
	raise TransitionError(f"{value!r} is not an ISA-88 state")


def apply_command(state, command: str) -> str:
	"""The state a command moves `state` to; TransitionError when the command is refused there."""
	state = normalise_state(state)
	command = (command or "").strip().title()
	if command not in COMMANDS:
		raise TransitionError(f"{command!r} is not an ISA-88 command")
	target = COMMAND_TRANSITIONS.get((state, command))
	if target is None:
		raise TransitionError(f"{command} is not allowed in {state}")
	return target


def allowed_commands(state) -> list[str]:
	state = normalise_state(state)
	return [command for command in COMMANDS if (state, command) in COMMAND_TRANSITIONS]


def is_valid_change(previous, current) -> bool:
	"""Whether a controller may report `current` right after `previous`: through a command, an
	automatic completion, or no change. A gateway that polls can miss a transient state, so a jump
	over one transient state (Holding between Running and Held) also counts as valid."""
	previous, current = normalise_state(previous), normalise_state(current)
	if previous == current:
		return True
	reachable = set(COMMAND_TRANSITIONS_FROM.get(previous, ()))
	if previous in AUTOMATIC_TRANSITIONS:
		reachable.add(AUTOMATIC_TRANSITIONS[previous])
	reachable |= {TRANSIENT_STATES[s] for s in list(reachable) if s in TRANSIENT_STATES}
	return current in reachable


COMMAND_TRANSITIONS_FROM: dict[str, tuple[str, ...]] = {}
for (_from, _command), _to in COMMAND_TRANSITIONS.items():
	COMMAND_TRANSITIONS_FROM[_from] = (*COMMAND_TRANSITIONS_FROM.get(_from, ()), _to)


def machine_state(state) -> str:
	return MACHINE_STATE[normalise_state(state)]


def state_map_text() -> str:
	"""The `state_map` of a Machine Node Map row for an OPC UA node holding an ISA-88 state, by
	number and by name: paste it into the row and set its event type to State."""
	lines = [f"{number}={MACHINE_STATE[name]}" for name, number in STATES.items()]
	lines += [f"{name}={MACHINE_STATE[name]}" for name in STATES]
	return "\n".join(lines)


@dataclass(frozen=True)
class PhaseObservation:
	"""One state a batch controller reported for a procedural element."""

	batch_id: str
	element: str  # the phase, operation or unit procedure name
	state: str
	timestamp: datetime
	unit: str = ""
	recipe: str = ""


def batch_events(observations: list[PhaseObservation]):
	"""Process-mining events for a run of phase states: one case per batch, the element as the
	activity. Entering Running from Idle starts the activity and entering Complete completes it;
	a hold, stop or abort is its own activity (`<element> held`) from entry to leaving it. Each event
	names the batch, unit and recipe as objects, for OCEL export. Changes the state model does not
	allow are kept and marked `isa88_valid: False`. Each unit keeps its own history, so two units
	running a phase of the same name in one batch stay apart. The event log orders equal timestamps
	start first, so a start that follows a completion of the same element at the same instant moves
	one microsecond later, and later events of that element never sort before it."""
	from foames.foames_process_mining.eventlog import COMPLETE, START

	exceptional = {"Held": "held", "Stopped": "stopped", "Aborted": "aborted"}
	events = []
	last: dict[tuple[str, str, str], str] = {}
	clock: dict[tuple[str, str, str], tuple[datetime, datetime | None]] = {}
	for obs in sorted(observations, key=lambda o: (o.timestamp, o.batch_id, o.unit, o.element)):
		state = normalise_state(obs.state)
		key = (obs.batch_id, obs.unit, obs.element)
		previous = last.get(key)
		last[key] = state
		if previous == state:
			continue
		valid = previous is None or is_valid_change(previous, state)
		objects = {"batch": [obs.batch_id]}
		if obs.unit:
			objects["unit"] = [obs.unit]
		if obs.recipe:
			objects["recipe"] = [obs.recipe]
		attributes = {"isa88_state": state, "isa88_valid": valid}

		steps = []
		ending = exceptional.get(previous or "")
		if ending:
			steps.append((f"{obs.element} {ending}", COMPLETE))
		if state == "Running" and previous in (None, "Idle"):
			steps.append((obs.element, START))
		elif state == "Complete":
			steps.append((obs.element, COMPLETE))
		elif state in exceptional:
			steps.append((f"{obs.element} {exceptional[state]}", START))
		for activity, lifecycle in steps:
			at = _slot(clock, key, lifecycle == START, obs.timestamp)
			events.append(_event(obs, objects, attributes, activity, lifecycle, at))
	return events


def _slot(clock: dict, key: tuple, is_start: bool, timestamp: datetime) -> datetime:
	"""The timestamp for an element's next event: never before its last event, and a start strictly
	after its last completion, so the log's start-first tie order keeps the element's sequence."""
	emitted, completed = clock.get(key, (timestamp, None))
	at = max(timestamp, emitted)
	if is_start and completed is not None and at <= completed:
		at = completed + timedelta(microseconds=1)
	clock[key] = (at, completed if is_start else at)
	return at


def _event(
	obs: PhaseObservation,
	objects: dict,
	attributes: dict,
	activity: str,
	lifecycle: str,
	at: datetime,
) -> Event:
	from foames.foames_process_mining.eventlog import Event

	return Event(
		case_id=obs.batch_id,
		activity=activity,
		timestamp=at,
		resource=obs.unit or None,
		lifecycle=lifecycle,
		attributes=dict(attributes),
		objects=dict(objects),
	)
