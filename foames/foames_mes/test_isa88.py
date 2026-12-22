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


"""Pure tests for the ISA-88 state model and its OPC UA information model."""

import os
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

from foames.foames_mes import isa88, isa88_nodeset
from foames.foames_mes.gateway.mapping import STATE_ALIASES, normalise_state, parse_state_map

NODESET = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "opcua", "FoaMES.ISA88.NodeSet2.xml")
UA = "{" + isa88_nodeset.UA_NS + "}"
T0 = datetime(2026, 12, 21, 8, 0)


def at(minutes):
	return T0 + timedelta(minutes=minutes)


class TestStateModel(unittest.TestCase):
	def test_twelve_states_numbered_once(self):
		self.assertEqual(len(isa88.STATES), 12)
		self.assertEqual(sorted(isa88.STATES.values()), list(range(1, 13)))
		self.assertEqual(set(isa88.MACHINE_STATE), set(isa88.STATES))

	def test_commands(self):
		self.assertEqual(isa88.apply_command("Idle", "start"), "Running")
		self.assertEqual(isa88.apply_command(2, "Hold"), "Holding")
		self.assertEqual(isa88.apply_command("held", "Restart"), "Restarting")
		self.assertEqual(isa88.apply_command("Aborted", "Reset"), "Idle")
		self.assertEqual(isa88.allowed_commands("Idle"), ["Start"])
		self.assertEqual(isa88.allowed_commands("Paused"), ["Resume", "Hold", "Stop", "Abort"])
		for state, command in (
			("Idle", "Stop"),
			("Complete", "Abort"),
			("Running", "Resume"),
			("Held", "Pause"),
		):
			with self.subTest(state=state, command=command), self.assertRaises(isa88.TransitionError):
				isa88.apply_command(state, command)
		with self.assertRaises(isa88.TransitionError):
			isa88.apply_command("Idle", "Launch")

	def test_every_state_but_idle_can_reach_a_final_state_and_every_final_state_resets(self):
		for state in isa88.STATES:
			reachable, frontier = {state}, [state]
			while frontier:
				current = frontier.pop()
				nexts = list(isa88.COMMAND_TRANSITIONS_FROM.get(current, ()))
				if current in isa88.AUTOMATIC_TRANSITIONS:
					nexts.append(isa88.AUTOMATIC_TRANSITIONS[current])
				for target in nexts:
					if target not in reachable:
						reachable.add(target)
						frontier.append(target)
			self.assertTrue(reachable & isa88.FINAL_STATES or state == "Idle", state)
			self.assertIn("Idle", reachable, state)

	def test_valid_changes_allow_a_missed_transient_state(self):
		self.assertTrue(isa88.is_valid_change("Running", "Held"))
		self.assertTrue(isa88.is_valid_change("Running", "Complete"))
		self.assertTrue(isa88.is_valid_change("Held", "Running"))
		self.assertTrue(isa88.is_valid_change("Idle", "Idle"))
		self.assertFalse(isa88.is_valid_change("Idle", "Complete"))
		self.assertFalse(isa88.is_valid_change("Aborted", "Running"))

	def test_normalise_state(self):
		self.assertEqual(isa88.normalise_state("7"), "Held")
		self.assertEqual(isa88.normalise_state(" aborted "), "Aborted")
		for value in (0, 13, "Executing", True, None):
			with self.subTest(value=value), self.assertRaises(isa88.TransitionError):
				isa88.normalise_state(value)


class TestGatewayStates(unittest.TestCase):
	def test_state_names_are_gateway_aliases(self):
		for name, machine_state in isa88.MACHINE_STATE.items():
			self.assertEqual(normalise_state(name), STATE_ALIASES[name.lower()], name)
			if name != "Stopped":
				self.assertEqual(STATE_ALIASES[name.lower()], machine_state)

	def test_state_map_covers_numbers_and_names(self):
		mapping = parse_state_map(isa88.state_map_text())
		self.assertEqual(mapping["7"], "Down")
		self.assertEqual(mapping["2"], "Running")
		self.assertEqual(mapping["Paused"], "Idle")
		self.assertEqual(len(mapping), 24)


class TestBatchEvents(unittest.TestCase):
	def test_phase_run_with_a_hold(self):
		obs = [
			isa88.PhaseObservation("B-1", "Charge", "Idle", at(0), unit="R-101", recipe="Recipe-A"),
			isa88.PhaseObservation("B-1", "Charge", "Running", at(1), unit="R-101", recipe="Recipe-A"),
			isa88.PhaseObservation("B-1", "Charge", "Running", at(2), unit="R-101", recipe="Recipe-A"),
			isa88.PhaseObservation("B-1", "Charge", "Held", at(5), unit="R-101", recipe="Recipe-A"),
			isa88.PhaseObservation("B-1", "Charge", "Running", at(9), unit="R-101", recipe="Recipe-A"),
			isa88.PhaseObservation("B-1", "Charge", "Complete", at(12), unit="R-101", recipe="Recipe-A"),
		]
		events = isa88.batch_events(obs)
		self.assertEqual(
			[(e.activity, e.lifecycle, e.timestamp) for e in events],
			[
				("Charge", "start", at(1)),
				("Charge held", "start", at(5)),
				("Charge held", "complete", at(9)),
				("Charge", "complete", at(12)),
			],
		)
		self.assertEqual(events[0].objects, {"batch": ["B-1"], "unit": ["R-101"], "recipe": ["Recipe-A"]})
		self.assertTrue(all(e.attributes["isa88_valid"] for e in events))

	def test_disallowed_changes_are_kept_and_marked(self):
		events = isa88.batch_events(
			[
				isa88.PhaseObservation("B-2", "Mix", "Idle", at(0)),
				isa88.PhaseObservation("B-2", "Mix", "Complete", at(3)),
			]
		)
		self.assertEqual(len(events), 1)
		self.assertFalse(events[0].attributes["isa88_valid"])

	def test_units_sharing_a_phase_name_keep_their_own_history(self):
		events = isa88.batch_events(
			[
				isa88.PhaseObservation("B-3", "Charge", "Idle", at(0), unit="R-1"),
				isa88.PhaseObservation("B-3", "Charge", "Idle", at(0), unit="R-2"),
				isa88.PhaseObservation("B-3", "Charge", "Running", at(1), unit="R-1"),
				isa88.PhaseObservation("B-3", "Charge", "Running", at(2), unit="R-2"),
				isa88.PhaseObservation("B-3", "Charge", "Complete", at(3), unit="R-1"),
				isa88.PhaseObservation("B-3", "Charge", "Complete", at(4), unit="R-2"),
			]
		)
		self.assertEqual(
			[(e.resource, e.lifecycle) for e in events],
			[("R-1", "start"), ("R-2", "start"), ("R-1", "complete"), ("R-2", "complete")],
		)
		self.assertTrue(all(e.attributes["isa88_valid"] for e in events))

	def test_a_hold_ends_before_the_stop_it_turns_into(self):
		from foames.foames_process_mining.eventlog import EventLog

		events = isa88.batch_events(
			[
				isa88.PhaseObservation("B-4", "Heat", "Running", at(0)),
				isa88.PhaseObservation("B-4", "Heat", "Held", at(2)),
				isa88.PhaseObservation("B-4", "Heat", "Stopped", at(5)),
			]
		)
		ordered = [(e.activity, e.lifecycle) for e in EventLog(events)]
		self.assertEqual(
			ordered,
			[
				("Heat", "start"),
				("Heat held", "start"),
				("Heat held", "complete"),
				("Heat stopped", "start"),
			],
		)

	def test_a_stop_reset_at_the_same_instant_completes_after_it_starts(self):
		from foames.foames_process_mining.eventlog import EventLog

		events = isa88.batch_events(
			[
				isa88.PhaseObservation("B-5", "Dose", "Running", at(0)),
				isa88.PhaseObservation("B-5", "Dose", "Held", at(2)),
				isa88.PhaseObservation("B-5", "Dose", "Stopped", at(4)),
				isa88.PhaseObservation("B-5", "Dose", "Idle", at(4)),
			]
		)
		ordered = [(e.activity, e.lifecycle) for e in EventLog(events)]
		self.assertEqual(
			ordered,
			[
				("Dose", "start"),
				("Dose held", "start"),
				("Dose held", "complete"),
				("Dose stopped", "start"),
				("Dose stopped", "complete"),
			],
		)
		stopped = [e.timestamp for e in events if e.activity == "Dose stopped"]
		self.assertLessEqual(stopped[0], stopped[1])


class TestNodeSet(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.text = isa88_nodeset.build()
		cls.root = ET.fromstring(cls.text)  # nosec B314 -- XML this test just built
		cls.nodes = {n.get("NodeId"): n for n in cls.root if n.get("NodeId")}

	def test_committed_file_matches_the_builder(self):
		with open(NODESET, encoding="utf-8") as handle:
			self.assertEqual(handle.read(), self.text, "run python -m foames.foames_mes.isa88_nodeset")

	def test_every_local_reference_resolves_and_is_mirrored(self):
		for node_id, node in self.nodes.items():
			for ref in node.iter(UA + "Reference"):
				target = ref.text
				if target.startswith("ns=1;"):
					self.assertIn(target, self.nodes, f"{node_id} -> {target}")
				if (
					ref.get("ReferenceType") in ("HasComponent", "HasProperty")
					and ref.get("IsForward") != "false"
				):
					back = [
						r.text
						for r in self.nodes[target].iter(UA + "Reference")
						if r.get("ReferenceType") == ref.get("ReferenceType")
						and r.get("IsForward") == "false"
					]
					self.assertEqual(back, [node_id])

	def test_states_and_transitions_follow_the_model(self):
		by_name = {n.get("BrowseName"): n for n in self.nodes.values()}
		for name, number in isa88.STATES.items():
			state = by_name[f"1:{name}"]
			refs = {r.get("ReferenceType"): r.text for r in state.iter(UA + "Reference")}
			prop = self.nodes[refs["HasProperty"]]
			self.assertEqual(prop.find(f"{UA}Value/{{{isa88_nodeset.TYPES_NS}}}UInt32").text, str(number))
		transitions = [
			n
			for n in self.nodes.values()
			if any(r.text == isa88_nodeset.TRANSITION_TYPE for r in n.iter(UA + "Reference"))
		]
		self.assertEqual(len(transitions), len(isa88.COMMAND_TRANSITIONS) + len(isa88.AUTOMATIC_TRANSITIONS))
		self.assertEqual(len({t.get("BrowseName") for t in transitions}), len(transitions))
		caused = [
			t
			for t in transitions
			if any(r.get("ReferenceType") == "HasCause" for r in t.iter(UA + "Reference"))
		]
		self.assertEqual(len(caused), len(isa88.COMMAND_TRANSITIONS))

	def test_element_types(self):
		names = {n.get("BrowseName") for n in self.nodes.values() if n.tag == UA + "UAObjectType"}
		self.assertEqual(
			names,
			{
				"1:ProceduralStateMachineType",
				"1:ProceduralElementType",
				"1:ProcedureType",
				"1:UnitProcedureType",
				"1:OperationType",
				"1:PhaseType",
			},
		)


if __name__ == "__main__":
	unittest.main()
