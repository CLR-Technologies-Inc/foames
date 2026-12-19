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

"""Tests for the MTConnect bridge, against small documents written for these tests."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from foames_mtconnect import agent, config, mapping
from foames_mtconnect.__main__ import main
from foames_mtconnect.agent import AgentClient, AgentError, parse_devices, parse_streams
from foames_mtconnect.mapping import DeviceMapper
from foames_mtconnect.poller import Checkpoint, Poller
from foames_mtconnect.sender import SendError, WebhookSender

NS_DEVICES = "urn:example.org:Devices:9.9"
NS_STREAMS = "urn:example.org:Streams:9.9"
INSTANCE = "1700000001"


def devices_doc(good_count=False, instance=INSTANCE) -> bytes:
	good = '<DataItem id="pc_good" type="PART_COUNT" subType="GOOD" category="EVENT"/>' if good_count else ""
	return f"""<?xml version="1.0"?>
<MTConnectDevices xmlns="{NS_DEVICES}">
  <Header instanceId="{instance}" version="9.9" creationTime="2026-12-03T10:00:00Z"/>
  <Devices>
    <Device id="d1" name="mill-a" uuid="uuid-mill-a">
      <DataItems><DataItem id="avail" type="AVAILABILITY" category="EVENT"/></DataItems>
      <Components>
        <Controller id="ctl" name="ctl">
          <DataItems>
            <DataItem id="estop" type="EMERGENCY_STOP" category="EVENT"/>
            <DataItem id="system" type="SYSTEM" category="CONDITION"/>
          </DataItems>
          <Components><Path id="p1" name="path">
            <DataItems>
              <DataItem id="exec" type="EXECUTION" category="EVENT"/>
              <DataItem id="mode" type="CONTROLLER_MODE" category="EVENT"/>
              <DataItem id="pc" type="PART_COUNT" category="EVENT"/>
              {good}
              <DataItem id="pc_target" type="PART_COUNT" subType="TARGET" category="EVENT"/>
              <DataItem id="msg" type="MESSAGE" category="EVENT"/>
              <DataItem id="load" name="Sload" type="LOAD" category="SAMPLE" units="PERCENT"/>
            </DataItems>
          </Path></Components>
        </Controller>
      </Components>
    </Device>
    <Device id="d2" name="lathe-b" uuid="uuid-lathe-b">
      <DataItems><DataItem id="b_exec" type="EXECUTION" category="EVENT"/></DataItems>
    </Device>
  </Devices>
</MTConnectDevices>""".encode()


def streams_doc(
	items,
	*,
	instance=INSTANCE,
	first=1,
	next_seq=100,
	last=99,
	device="mill-a",
	created="2026-12-03T12:00:00Z",
) -> bytes:
	"""items: (group, element, attrs dict, text) tuples for one device's component stream."""
	groups: dict[str, list[str]] = {}
	for group, element, attrs, text in items:
		attr = " ".join(f'{k}="{v}"' for k, v in attrs.items())
		groups.setdefault(group, []).append(f"<{element} {attr}>{text}</{element}>")
	body = "".join(f"<{g}>{''.join(v)}</{g}>" for g, v in groups.items())
	return f"""<?xml version="1.0"?>
<MTConnectStreams xmlns="{NS_STREAMS}">
  <Header instanceId="{instance}" firstSequence="{first}" nextSequence="{next_seq}" lastSequence="{last}" creationTime="{created}"/>
  <Streams><DeviceStream name="{device}" uuid="uuid-{device}">
    <ComponentStream component="Path" name="path">{body}</ComponentStream>
  </DeviceStream></Streams>
</MTConnectStreams>""".encode()


def ev(element, item, seq, text, ts="2026-12-03T10:00:00Z", **extra):
	return ("Events", element, {"dataItemId": item, "sequence": seq, "timestamp": ts, **extra}, text)


def cond(level, item, seq, text="", ts="2026-12-03T10:00:00Z", **extra):
	attrs = {"dataItemId": item, "sequence": seq, "timestamp": ts, "type": "SYSTEM", **extra}
	return ("Condition", level, attrs, text)


def error_doc(code) -> bytes:
	return f"""<MTConnectError xmlns="{NS_STREAMS}"><Header instanceId="{INSTANCE}"/>
<Errors><Error errorCode="{code}">not in the buffer</Error></Errors></MTConnectError>""".encode()


class Response(io.BytesIO):
	def __enter__(self):
		return self

	def __exit__(self, *exc):
		return False


class FakeAgent:
	"""An opener answering by request name; records every request."""

	def __init__(self, answers):
		self.answers = answers
		self.requests = []

	def __call__(self, request, timeout=None):
		self.requests.append(request)
		assert request.get_method() == "GET", "the bridge must only GET from an agent"
		name = request.full_url.split("://", 1)[1].split("/", 1)[1].split("?", 1)[0].rsplit("/", 1)[-1]
		answer = self.answers[name]
		if callable(answer):
			answer = answer(request)
		if isinstance(answer, Exception):
			raise answer
		return Response(answer)


def mill_device():
	_, devices = parse_devices(devices_doc())
	return devices[0]


def observations(items, **kw):
	return parse_streams(streams_doc(items, **kw), {"mill-a": mill_device()})[1]


class ParserTests(unittest.TestCase):
	def test_probe_collects_devices_and_items_across_components(self):
		header, devices = parse_devices(devices_doc())
		self.assertEqual(header.instance_id, INSTANCE)
		self.assertEqual([d.name for d in devices], ["mill-a", "lathe-b"])
		mill = devices[0]
		self.assertEqual(mill.uuid, "uuid-mill-a")
		self.assertIn("exec", mill.items)
		self.assertEqual(mill.items["load"].name, "Sload")
		self.assertEqual(mill.items["pc_target"].sub_type, "TARGET")
		self.assertNotIn("b_exec", mill.items)

	def test_streams_sorted_by_sequence_with_types_from_the_probe(self):
		obs = observations(
			[ev("Execution", "exec", 12, "ACTIVE"), ev("Availability", "avail", 3, "AVAILABLE")]
		)
		self.assertEqual([o.sequence for o in obs], [3, 12])
		self.assertEqual(obs[1].type, "EXECUTION")
		self.assertEqual(obs[1].value, "ACTIVE")

	def test_type_from_element_name_without_a_probe(self):
		_, obs = parse_streams(streams_doc([ev("PartCount", "pc", 5, "7")]))
		self.assertEqual(obs[0].type, "PART_COUNT")
		self.assertEqual(agent.upper_snake("EmergencyStop"), "EMERGENCY_STOP")

	def test_doctype_and_entities_are_refused(self):
		bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><MTConnectStreams/>'
		with self.assertRaisesRegex(AgentError, "DOCTYPE"):
			parse_streams(bomb)

	def test_error_document_carries_its_code(self):
		with self.assertRaises(AgentError) as raised:
			parse_streams(error_doc("OUT_OF_RANGE"))
		self.assertEqual(raised.exception.code, "OUT_OF_RANGE")

	def test_wrong_document_and_malformed_xml(self):
		with self.assertRaisesRegex(AgentError, "MTConnectStreams"):
			parse_streams(devices_doc())
		with self.assertRaisesRegex(AgentError, "well-formed"):
			parse_streams(b"<MTConnectStreams>")

	def test_client_builds_paths_and_refuses_other_schemes(self):
		client = AgentClient("http://agent.local:5000/", device="mill a")
		self.assertEqual(
			client.url("sample", {"from": 5, "count": 10, "at": None}),
			"http://agent.local:5000/mill%20a/sample?from=5&count=10",
		)
		with self.assertRaises(AgentError):
			AgentClient("file:///etc/passwd")

	def test_client_reads_error_document_from_http_error(self):
		def fail(request):
			return urllib.error.HTTPError(
				request.full_url, 404, "x", {}, io.BytesIO(error_doc("OUT_OF_RANGE"))
			)

		client = AgentClient("http://agent.local:5000", opener=FakeAgent({"sample": fail}))
		with self.assertRaises(AgentError) as raised:
			client.sample(start=1)
		self.assertEqual(raised.exception.code, "OUT_OF_RANGE")


class MapperTests(unittest.TestCase):
	@staticmethod
	def mapper(**kw):
		return DeviceMapper("mill-1", mill_device(), instance=INSTANCE, **kw)

	@staticmethod
	def feed(mapper, items):
		events = []
		for obs in observations(items):
			events += mapper.observe(obs)
		return events

	@staticmethod
	def states(events):
		return [e["state"] for e in events if e["type"] == "State"]

	def test_execution_drives_state_and_repeats_are_dropped(self):
		m = self.mapper()
		events = self.feed(
			m,
			[
				ev("Availability", "avail", 1, "AVAILABLE"),
				ev("Execution", "exec", 2, "READY"),
				ev("Execution", "exec", 3, "ACTIVE"),
				ev("Execution", "exec", 4, "ACTIVE"),
				ev("Execution", "exec", 5, "FEED_HOLD"),
			],
		)
		self.assertEqual(self.states(events), ["Idle", "Running", "Idle"])
		self.assertTrue(all(e["machine"] == "mill-1" for e in events))

	def test_unavailable_estop_and_setup(self):
		m = self.mapper()
		events = self.feed(
			m,
			[
				ev("Execution", "exec", 1, "READY"),
				ev("ControllerMode", "mode", 2, "MANUAL"),
				ev("EmergencyStop", "estop", 3, "TRIGGERED"),
				ev("EmergencyStop", "estop", 4, "ARMED"),
				ev("Availability", "avail", 5, "UNAVAILABLE"),
			],
		)
		self.assertEqual(self.states(events), ["Idle", "Setup", "Down", "Setup", "Unknown"])

	def test_execution_states_override(self):
		m = self.mapper(execution_states={"feed_hold": "Down"})
		events = self.feed(m, [ev("Execution", "exec", 1, "ACTIVE"), ev("Execution", "exec", 2, "FEED_HOLD")])
		self.assertEqual(self.states(events), ["Running", "Down"])
		with self.assertRaises(mapping.MappingError):
			self.mapper(execution_states={"READY": "Stopped"})

	def test_part_count_without_good_is_good_and_target_is_ignored(self):
		events = self.feed(
			self.mapper(),
			[
				ev("PartCount", "pc", 1, "41"),
				ev("PartCount", "pc_target", 2, "500", subType="TARGET"),
				ev("PartCount", "pc", 3, "UNAVAILABLE"),
			],
		)
		self.assertEqual([(e["counter"], e["value"]) for e in events], [("good", 41.0)])

	def test_part_count_all_becomes_total_when_good_is_reported(self):
		_, devices = parse_devices(devices_doc(good_count=True))
		m = DeviceMapper("mill-1", devices[0], instance=INSTANCE)
		obs = parse_streams(
			streams_doc(
				[
					ev("PartCount", "pc", 1, "50"),
					ev("PartCount", "pc_good", 2, "48", subType="GOOD"),
					ev("PartCount", "pc_bad", 3, "2", subType="BAD"),
				]
			),
			{"mill-a": devices[0]},
		)[1]
		events = [e for o in obs for e in m.observe(o)]
		self.assertEqual([e["counter"] for e in events], ["total", "good", "scrap"])

	def test_fault_alarms_once_holds_state_and_resends_it_when_cleared(self):
		m = self.mapper()
		events = self.feed(
			m,
			[
				ev("Execution", "exec", 1, "ACTIVE"),
				cond("Fault", "system", 2, "Spindle overload", nativeCode="2001", nativeSeverity="1"),
				cond("Fault", "system", 3, "Spindle overload", nativeCode="2001"),
				ev("Execution", "exec", 4, "READY"),
				cond("Normal", "system", 5),
			],
		)
		kinds = [(e["type"], e.get("state") or e.get("code")) for e in events]
		self.assertEqual(kinds, [("State", "Running"), ("Alarm", "2001"), ("State", "Idle")])
		self.assertIn("Spindle overload", events[1]["text"])
		self.assertEqual(events[1]["severity"], "1")

	def test_warning_is_a_message_unless_ignored(self):
		events = self.feed(self.mapper(), [cond("Warning", "system", 1, "Low lube", nativeCode="L1")])
		self.assertEqual(events[0]["type"], "Message")
		self.assertIn("Low lube", events[0]["text"])
		self.assertEqual(self.feed(self.mapper(warnings="ignore"), [cond("Warning", "system", 1, "x")]), [])

	def test_message_event_and_configured_items(self):
		rules = mapping.item_rules([{"match": "Sload", "name": "spindle_load", "scale": 0.5}])
		m = self.mapper(items=rules)
		obs = observations(
			[
				(
					"Samples",
					"Load",
					{
						"dataItemId": "load",
						"sequence": 1,
						"timestamp": "2026-12-03T10:00:00Z",
						"name": "Sload",
					},
					"80",
				),
				ev("Message", "msg", 2, "Tool change", nativeCode="M6"),
			]
		)
		events = [e for o in obs for e in m.observe(o)]
		self.assertEqual(events[0]["type"], "Measurement")
		self.assertEqual((events[0]["name"], events[0]["value"]), ("spindle_load", 40.0))
		self.assertEqual(events[1], {**events[1], "type": "Message", "text": "M6: Tool change"})

	def test_unlisted_samples_are_not_sent(self):
		obs = observations(
			[("Samples", "Load", {"dataItemId": "load", "sequence": 1, "timestamp": "t"}, "80")]
		)
		self.assertEqual(self.mapper().observe(obs[0]), [])

	def test_ids_are_stable_and_distinct(self):
		a = self.feed(self.mapper(), [ev("PartCount", "pc", 7, "1")])
		b = self.feed(self.mapper(), [ev("PartCount", "pc", 7, "1")])
		c = self.feed(self.mapper(), [ev("PartCount", "pc", 8, "1")])
		self.assertEqual(a[0]["id"], b[0]["id"])
		self.assertNotEqual(a[0]["id"], c[0]["id"])
		self.assertTrue(a[0]["id"].startswith("mtc-"))
		self.assertEqual(a[0]["provenance"]["sequence"], 7)

	def test_snapshot_sends_one_state_first_then_counts_then_alarms(self):
		m = self.mapper()
		events = m.snapshot(
			observations(
				[
					ev("Availability", "avail", 1, "AVAILABLE"),
					cond("Fault", "system", 2, "Door open", nativeCode="D1"),
					ev("Execution", "exec", 3, "ACTIVE"),
					ev("PartCount", "pc", 4, "12"),
				]
			)
		)
		self.assertEqual([e["type"] for e in events], ["State", "Count", "Alarm"])
		self.assertEqual(events[0]["state"], "Down")  # held by the active fault

	def test_paths_do_not_overwrite_each_other(self):
		m = self.mapper()
		events = self.feed(
			m,
			[
				ev("Execution", "exec", 1, "ACTIVE"),
				ev("Execution", "exec2", 2, "READY"),
				ev("PartCount", "pc", 3, "100"),
				ev("PartCount", "pc2", 4, "50"),
				ev("PartCount", "pc", 5, "101"),
			],
		)
		self.assertEqual(self.states(events), ["Running"])
		self.assertEqual([e["value"] for e in events if e["type"] == "Count"], [100, 150, 151])
		self.assertEqual(self.states(self.feed(m, [ev("Execution", "exec", 6, "READY")])), ["Idle"])

	def test_snapshot_sends_one_complete_total_per_counter(self):
		items = [
			ev("PartCount", "pc", 3, "100"),
			ev("PartCount", "pc2", 4, "50"),
			ev("PartCount", "bad", 5, "7", subType="BAD"),
		]
		for kwargs in ({}, {"marker": 10, "at": "2026-12-03T12:00:00Z"}):
			counts = [
				e for e in self.mapper().snapshot(observations(items), **kwargs) if e["type"] == "Count"
			]
			self.assertEqual([(e["counter"], e["value"]) for e in counts], [("good", 150), ("scrap", 7)])

	def test_a_path_that_reports_late_does_not_add_its_total_as_production(self):
		m = self.mapper()
		first = m.snapshot(
			observations([ev("PartCount", "pc", 3, "100"), ev("PartCount", "pc2", 4, "UNAVAILABLE")])
		)
		self.assertEqual([e["value"] for e in first if e["type"] == "Count"], [100])
		later = self.feed(m, [ev("PartCount", "pc2", 5, "50"), ev("PartCount", "pc2", 6, "51")])
		self.assertEqual([e["value"] for e in later if e["type"] == "Count"], [100, 101])
		again = m.snapshot(observations([ev("PartCount", "pc", 7, "102"), ev("PartCount", "pc2", 8, "51")]))
		self.assertEqual([e["value"] for e in again if e["type"] == "Count"], [103])

	def test_non_finite_scale_is_refused_and_overflow_dropped(self):
		for scale in ("nan", "inf", float("inf")):
			with self.assertRaises(mapping.MappingError):
				mapping.item_rules([{"match": "load", "scale": scale}])
		m = self.mapper(items=mapping.item_rules([{"match": "load", "scale": 1e308}]))
		self.assertEqual(
			self.feed(m, [("Samples", "Load", {"dataItemId": "load", "sequence": 1}, "1e10")]), []
		)

	def test_recovery_snapshot_resends_state_with_its_own_id_and_time(self):
		m = self.mapper()
		items = [ev("Execution", "exec", 3, "ACTIVE")]
		first = m.snapshot(observations(items), marker=10, at="2026-12-03T12:00:00Z")
		again = m.snapshot(observations(items), marker=10, at="2026-12-03T12:00:00Z")
		later = m.snapshot(observations(items), marker=40, at="2026-12-03T13:00:00Z")
		self.assertEqual(self.states(later), ["Running"])
		self.assertEqual(first[0]["id"], again[0]["id"])
		self.assertNotEqual(first[0]["id"], later[0]["id"])
		self.assertEqual(later[0]["timestamp"], "2026-12-03T13:00:00Z")

	def test_recovery_snapshot_with_an_active_fault_stays_down(self):
		items = [
			ev("Execution", "exec", 3, "ACTIVE"),
			cond("Fault", "system", 4, "Door open", nativeCode="D1"),
		]
		before = self.mapper().snapshot(observations(items), marker=10, at="2026-12-03T12:00:00Z")
		m = self.mapper()  # a fresh mapper after a gap, as the poller builds
		after = m.snapshot(observations(items), marker=40, at="2026-12-03T13:00:00Z")
		retry = self.mapper().snapshot(observations(items), marker=40, at="2026-12-03T13:00:00Z")
		self.assertEqual(self.states(after), ["Down"])
		alarm = lambda events: [e["id"] for e in events if e["type"] == "Alarm"]  # noqa: E731
		self.assertEqual(alarm(before), alarm(after))  # FoaMES drops it as a duplicate
		self.assertNotEqual(before[0]["id"], after[0]["id"])
		self.assertEqual([e["id"] for e in after], [e["id"] for e in retry])
		cleared = self.feed(m, [cond("Normal", "system", 41)])
		self.assertEqual(self.states(cleared), ["Running"])

	def test_priming_snapshot_sends_nothing_but_remembers(self):
		m = self.mapper()
		primed = m.snapshot(observations([ev("Execution", "exec", 1, "ACTIVE")]), emit=False)
		self.assertEqual(primed, [])
		self.assertEqual(self.states(self.feed(m, [ev("Execution", "exec", 2, "ACTIVE")])), [])


class PollerTests(unittest.TestCase):
	@staticmethod
	def poller(answers, checkpoint=None, machines=None):
		fake = FakeAgent(answers)
		client = AgentClient("http://agent.local:5000", opener=fake)
		poller = Poller(
			client,
			machines=machines if machines is not None else {"uuid-mill-a": "mill-1"},
			checkpoint=checkpoint or Checkpoint(None),
		)
		return poller, fake

	def test_fresh_start_then_sample_from_next_sequence(self):
		answers = {
			"probe": devices_doc(),
			"current": streams_doc(
				[ev("Execution", "exec", 10, "ACTIVE"), ev("PartCount", "pc", 11, "5")], next_seq=12, last=11
			),
			"sample": streams_doc([ev("PartCount", "pc", 12, "6")], first=1, next_seq=13, last=12),
		}
		poller, fake = self.poller(answers)
		first = poller.start()
		self.assertTrue(first.fresh)
		self.assertEqual([e["type"] for e in first.events], ["State", "Count"])
		second = poller.poll()
		self.assertEqual([(e["counter"], e["value"]) for e in second.events], [("good", 6.0)])
		self.assertIn("sample?from=12&count=1000", fake.requests[-1].full_url)
		self.assertEqual(poller.next_sequence, 13)

	def test_unmapped_devices_are_skipped(self):
		answers = {
			"probe": devices_doc(),
			"current": streams_doc(
				[ev("Execution", "b_exec", 3, "ACTIVE")], device="lathe-b", next_seq=4, last=3
			),
		}
		poller, _ = self.poller(answers)
		self.assertEqual(poller.start().events, [])
		self.assertEqual(set(poller.mappers), {"mill-a"})

	def test_no_mapping_uses_device_names(self):
		poller, _ = self.poller({"probe": devices_doc()}, machines={})
		poller.load_devices()
		self.assertEqual({m.machine for m in poller.mappers.values()}, {"mill-a", "lathe-b"})

	def test_out_of_range_starts_fresh(self):
		calls = {"n": 0}

		def current(request):
			calls["n"] += 1
			return streams_doc([ev("Execution", "exec", 50, "READY")], first=40, next_seq=51, last=50)

		answers = {
			"probe": devices_doc(),
			"current": current,
			"sample": lambda r: urllib.error.HTTPError(
				r.full_url, 400, "x", {}, io.BytesIO(error_doc("OUT_OF_RANGE"))
			),
		}
		poller, _ = self.poller(answers)
		poller.next_sequence = 5
		poller.instance_id = INSTANCE
		result = poller.poll()
		self.assertTrue(result.fresh)
		self.assertIn("no longer in the agent's buffer", result.gap)
		self.assertEqual(poller.next_sequence, 51)

	@staticmethod
	def counts(events):
		return [e["value"] for e in events if e["type"] == "Count"]

	@staticmethod
	def late_path_answers():
		return {
			"probe": devices_doc(),
			"current": streams_doc(
				[ev("PartCount", "pc", 3, "100"), ev("PartCount", "pc2", 4, "UNAVAILABLE")],
				next_seq=5,
				last=4,
			),
			"sample": streams_doc(
				[ev("PartCount", "pc2", 5, "50"), ev("PartCount", "pc2", 6, "51")], next_seq=7, last=6
			),
		}

	def test_counter_totals_carry_over_a_buffer_gap(self):
		answers = self.late_path_answers()
		poller, _ = self.poller(answers)
		self.assertEqual(self.counts(poller.start().events), [100])
		self.assertEqual(self.counts(poller.poll().events), [100, 101])
		answers["sample"] = streams_doc([], first=300, next_seq=400, last=399)
		answers["current"] = streams_doc(
			[ev("PartCount", "pc", 398, "100"), ev("PartCount", "pc2", 399, "52")], next_seq=400, last=399
		)
		result = poller.poll()
		self.assertTrue(result.gap)
		self.assertEqual(self.counts(result.events), [102])

	def test_counter_totals_carry_over_a_restart(self):
		with tempfile.TemporaryDirectory() as folder:
			path = os.path.join(folder, "state.json")
			poller, _ = self.poller(self.late_path_answers(), checkpoint=Checkpoint(path))
			poller.start()
			poller.poll()
			poller.commit()
			answers = {
				"probe": devices_doc(instance="2"),
				"current": streams_doc(
					[ev("PartCount", "pc", 1, "100"), ev("PartCount", "pc2", 2, "52")],
					instance="2",
					next_seq=3,
					last=2,
				),
			}
			restarted, _ = self.poller(answers, checkpoint=Checkpoint(path))
			self.assertEqual(self.counts(restarted.start().events), [102])

	def test_checkpoint_round_trips_the_outbox_and_rejects_a_malformed_one(self):
		with tempfile.TemporaryDirectory() as folder:
			path = os.path.join(folder, "state.json")
			Checkpoint(path).save(INSTANCE, 9, {}, [{"id": "mtc-a"}])
			self.assertEqual(Checkpoint(path).pending, [{"id": "mtc-a"}])
			Checkpoint(path).save(INSTANCE, 10)
			self.assertEqual(Checkpoint(path).pending, [])
			with open(path, "w") as f:
				json.dump({"instance_id": INSTANCE, "next_sequence": 1, "pending": "oops"}, f)
			with self.assertRaises(ValueError):
				Checkpoint(path)

	def test_counter_totals_survive_a_stop_between_post_and_checkpoint(self):
		with tempfile.TemporaryDirectory() as folder:
			path = os.path.join(folder, "state.json")
			poller, _ = self.poller(self.late_path_answers(), checkpoint=Checkpoint(path))
			self.assertEqual(self.counts(poller.start().events), [100])
			poller.stage([])  # the post reaches FoaMES, then the process stops before commit
			answers = {
				"probe": devices_doc(),
				"current": streams_doc(
					[ev("PartCount", "pc", 5, "100"), ev("PartCount", "pc2", 6, "50")], next_seq=7, last=6
				),
			}
			restarted, _ = self.poller(answers, checkpoint=Checkpoint(path))
			self.assertEqual(restarted.start().events, [])  # resumes after the batch FoaMES holds

	def test_counter_totals_are_not_replayed_after_a_stop_with_an_existing_checkpoint(self):
		with tempfile.TemporaryDirectory() as folder:
			path = os.path.join(folder, "state.json")
			answers = {
				"probe": devices_doc(),
				"current": streams_doc([ev("PartCount", "pc", 3, "100")], next_seq=4, last=3),
				"sample": streams_doc(
					[ev("PartCount", "pc", 4, "101"), ev("PartCount", "pc", 5, "102")], next_seq=6, last=5
				),
			}
			poller, _ = self.poller(answers, checkpoint=Checkpoint(path))
			self.assertEqual(self.counts(poller.start().events), [100])
			poller.commit()
			self.assertEqual(self.counts(poller.poll().events), [101, 102])
			poller.stage([])  # the post reaches FoaMES, then the process stops before commit
			answers = {
				"probe": devices_doc(),
				"current": streams_doc([ev("PartCount", "pc", 5, "102")], next_seq=6, last=5),
				"sample": streams_doc([ev("PartCount", "pc", 6, "103")], next_seq=7, last=6),
			}
			restarted, fake = self.poller(answers, checkpoint=Checkpoint(path))
			self.assertEqual(restarted.start().events, [])
			self.assertIn("at=5", fake.requests[-1].full_url)
			self.assertEqual(self.counts(restarted.poll().events), [103])

	def test_new_instance_starts_fresh(self):
		answers = {
			"probe": devices_doc(instance="2"),
			"current": streams_doc([ev("Execution", "exec", 1, "ACTIVE")], instance="2", next_seq=2, last=1),
			"sample": streams_doc([], instance="2", next_seq=2, last=1),
		}
		poller, _ = self.poller(answers)
		poller.next_sequence, poller.instance_id = 900, INSTANCE
		poller.load_devices()
		result = poller.poll()
		self.assertTrue(result.fresh)
		self.assertIn("restarted", result.gap)
		self.assertEqual(result.events[0]["provenance"]["instance"], "2")

	def test_buffer_overrun_is_reported(self):
		answers = {
			"probe": devices_doc(),
			"current": streams_doc([], first=300, next_seq=400, last=399),
			"sample": streams_doc([], first=300, next_seq=400, last=399),
		}
		poller, _ = self.poller(answers)
		poller.load_devices()
		poller.next_sequence, poller.instance_id = 100, INSTANCE
		result = poller.poll()
		self.assertIn("200 observations left", result.gap)

	def test_resume_from_checkpoint_primes_without_sending(self):
		with tempfile.TemporaryDirectory() as folder:
			path = os.path.join(folder, "state.json")
			Checkpoint(path).save(INSTANCE, 20)
			answers = {
				"probe": devices_doc(),
				"current": streams_doc([ev("Execution", "exec", 15, "ACTIVE")], next_seq=25, last=24),
				"sample": streams_doc(
					[ev("Execution", "exec", 21, "ACTIVE"), ev("Execution", "exec", 22, "READY")],
					next_seq=25,
					last=24,
				),
			}
			poller, fake = self.poller(answers, checkpoint=Checkpoint(path))
			self.assertEqual(poller.start().events, [])
			self.assertIn("current?at=19", fake.requests[-1].full_url)
			events = poller.poll().events
			self.assertEqual([e["state"] for e in events], ["Idle"])
			poller.commit()
			with open(path) as f:
				saved = json.load(f)
			self.assertEqual((saved["instance_id"], saved["next_sequence"]), (INSTANCE, 25))

	def test_resume_after_agent_restart_starts_fresh(self):
		with tempfile.TemporaryDirectory() as folder:
			path = os.path.join(folder, "state.json")
			Checkpoint(path).save("old-instance", 20)
			answers = {
				"probe": devices_doc(),
				"current": streams_doc([ev("Execution", "exec", 3, "ACTIVE")], next_seq=4, last=3),
			}
			poller, _ = self.poller(answers, checkpoint=Checkpoint(path))
			result = poller.start()
			self.assertTrue(result.fresh)
			self.assertEqual([e["state"] for e in result.events], ["Running"])

	def test_resume_keeps_checkpoint_when_agent_is_unreachable(self):
		with tempfile.TemporaryDirectory() as folder:
			path = os.path.join(folder, "state.json")
			Checkpoint(path).save(INSTANCE, 20)
			down = urllib.error.URLError("connection refused")
			poller, _ = self.poller({"probe": devices_doc(), "current": down}, checkpoint=Checkpoint(path))
			with self.assertRaises(AgentError):
				poller.start()
			self.assertEqual(Checkpoint(path).next_sequence, 20)

	def test_checkpoint_folder_is_created(self):
		with tempfile.TemporaryDirectory() as folder:
			path = os.path.join(folder, "new", "state.json")
			Checkpoint(path).save(INSTANCE, 5)
			self.assertEqual(Checkpoint(path).next_sequence, 5)


class ConfigTests(unittest.TestCase):
	def test_secrets_and_unknown_keys_are_refused(self):
		with self.assertRaisesRegex(mapping.MappingError, "secrets"):
			config.from_dict({"agent": "http://a", "password": "x"})
		with self.assertRaisesRegex(mapping.MappingError, "unknown"):
			config.from_dict({"agent": "http://a", "colour": "x"})
		with self.assertRaisesRegex(mapping.MappingError, "agent"):
			config.from_dict({})
		with self.assertRaisesRegex(mapping.MappingError, "warnings"):
			config.from_dict({"agent": "http://a", "warnings": "loud"})
		with self.assertRaisesRegex(mapping.MappingError, "as must be"):
			config.from_dict({"agent": "http://a", "items": [{"match": "x", "as": "write"}]})

	def test_bad_numbers_and_checkpoint_are_configuration_errors(self):
		with self.assertRaisesRegex(mapping.MappingError, "timeout"):
			config.from_dict({"agent": "http://a", "timeout": None})
		with self.assertRaisesRegex(mapping.MappingError, "count"):
			config.from_dict({"agent": "http://a", "count": "abc"})
		with tempfile.TemporaryDirectory() as folder:
			path = os.path.join(folder, "state.json")
			Path(path).write_text("{not json", encoding="utf-8")
			with self.assertRaisesRegex(mapping.MappingError, "checkpoint"):
				config.from_dict({"agent": "http://a"}, checkpoint=path)

	def test_example_configuration_loads(self):
		example = Path(__file__).resolve().parents[1] / "examples" / "mtconnect.json"
		poller = config.load(str(example))
		self.assertTrue(poller.client.base_url.startswith("http"))


class SenderTests(unittest.TestCase):
	def test_plain_http_only_to_this_computer(self):
		with self.assertRaises(SendError):
			WebhookSender("http://foames.example.com", "s")
		WebhookSender("http://127.0.0.1:8000", "s")
		WebhookSender("https://foames.example.com", "s")

	def test_empty_secret_refused(self):
		with self.assertRaises(SendError):
			WebhookSender("https://foames.example.com", "")


class CommandTests(unittest.TestCase):
	@staticmethod
	def write_config(folder):
		path = os.path.join(folder, "c.json")
		with open(path, "w") as f:
			json.dump({"agent": "http://agent.local:5000", "machines": {"mill-a": "mill-1"}}, f)
		return path

	@staticmethod
	def answers():
		return {
			"probe": devices_doc(),
			"current": streams_doc([ev("Execution", "exec", 10, "ACTIVE")], next_seq=11, last=10),
			"sample": streams_doc([ev("PartCount", "pc", 11, "3")], next_seq=12, last=11),
		}

	def test_current_prints_events(self):
		with tempfile.TemporaryDirectory() as folder:
			out = io.StringIO()
			code = main(
				["current", "--config", self.write_config(folder)], opener=FakeAgent(self.answers()), out=out
			)
			self.assertEqual(code, 0)
			self.assertEqual(json.loads(out.getvalue().splitlines()[0])["state"], "Running")

	def test_probe_lists_use(self):
		with tempfile.TemporaryDirectory() as folder:
			out = io.StringIO()
			main(["probe", "--config", self.write_config(folder)], opener=FakeAgent(self.answers()), out=out)
			text = out.getvalue()
			self.assertIn("mill-a [uuid-mill-a] -> mill-1", text)
			self.assertIn("(skipped: no FoaMES machine)", text)
			self.assertRegex(text, r"exec .*state")

	def test_run_posts_and_commits(self):
		class FakeSender:
			def __init__(self):
				self.batches = []

			def send(self, events):
				self.batches.append(events)
				return {"accepted": [e["id"] for e in events], "rejected": []}

		with tempfile.TemporaryDirectory() as folder:
			checkpoint = os.path.join(folder, "state.json")
			sender = FakeSender()
			code = main(
				["run", "--config", self.write_config(folder), "--checkpoint", checkpoint],
				opener=FakeAgent(self.answers()),
				sender=sender,
				sleep=lambda s: None,
				passes=2,
			)
			self.assertEqual(code, 0)
			self.assertEqual([[e["type"] for e in b] for b in sender.batches], [["State"], ["Count"]])
			with open(checkpoint) as f:
				self.assertEqual(json.load(f)["next_sequence"], 12)

	def test_run_keeps_events_when_send_fails(self):
		class Flaky:
			def __init__(self):
				self.calls = 0

			def send(self, events):
				self.calls += 1
				if self.calls == 1:
					raise SendError("down")
				return {"accepted": [e["id"] for e in events], "rejected": []}

		with tempfile.TemporaryDirectory() as folder:
			sender = Flaky()
			main(
				[
					"run",
					"--config",
					self.write_config(folder),
					"--checkpoint",
					os.path.join(folder, "s.json"),
				],
				opener=FakeAgent(self.answers()),
				sender=sender,
				sleep=lambda s: None,
				passes=1,
			)
			self.assertEqual(sender.calls, 2)

	def test_unconfirmed_post_is_delivered_after_a_crash(self):
		class Crashes:
			"""FoaMES never answers the first post: the process dies mid-request."""

			@staticmethod
			def send(events):
				raise KeyboardInterrupt

		class Records:
			def __init__(self):
				self.batches = []

			def send(self, events):
				self.batches.append(events)
				return {"accepted": [e["id"] for e in events], "rejected": []}

		with tempfile.TemporaryDirectory() as folder:
			checkpoint = os.path.join(folder, "state.json")
			config_path = self.write_config(folder)
			argv = ["run", "--config", config_path, "--checkpoint", checkpoint]
			with self.assertRaises(KeyboardInterrupt):
				main(argv, opener=FakeAgent(self.answers()), sender=Crashes(), sleep=lambda s: None, passes=1)
			with open(checkpoint) as f:
				staged = json.load(f)
			self.assertEqual([e["type"] for e in staged["pending"]], ["State"])
			sender = Records()
			code = main(argv, opener=FakeAgent(self.answers()), sender=sender, sleep=lambda s: None, passes=1)
			self.assertEqual(code, 0)
			# The lost State event goes out first, with its original id, before anything new.
			self.assertEqual(sender.batches[0], staged["pending"])
			with open(checkpoint) as f:
				self.assertEqual(json.load(f)["pending"], [])

	def test_outbox_replay_retries_and_keeps_the_outbox_until_confirmed(self):
		class Down:
			calls = 0

			def send(self, events):
				self.calls += 1
				raise SendError("down")

		with tempfile.TemporaryDirectory() as folder:
			checkpoint = os.path.join(folder, "state.json")
			pending = [{"id": "mtc-1", "type": "State", "machine": "mill-1", "state": "Down"}]
			Checkpoint(checkpoint).save(INSTANCE, 11, {}, pending)
			sender = Down()
			code = main(
				["run", "--config", self.write_config(folder), "--checkpoint", checkpoint, "--once"],
				opener=FakeAgent(self.answers()),
				sender=sender,
				sleep=lambda s: None,
			)
			self.assertEqual((code, sender.calls), (1, 1))
			self.assertEqual(Checkpoint(checkpoint).pending, pending)

	def test_run_needs_site(self):
		with tempfile.TemporaryDirectory() as folder:
			code = main(["run", "--config", self.write_config(folder)], opener=FakeAgent(self.answers()))
			self.assertEqual(code, 2)

	def test_posting_needs_a_checkpoint(self):
		# A restart without one would send raw sums against the totals FoaMES already holds.
		class Sender:
			calls = 0

			def send(self, events):
				self.calls += 1
				return {"accepted": [e["id"] for e in events], "rejected": []}

		with tempfile.TemporaryDirectory() as folder:
			sender = Sender()
			code = main(
				["run", "--config", self.write_config(folder)],
				opener=FakeAgent(self.answers()),
				sender=sender,
				passes=1,
			)
			self.assertEqual((code, sender.calls), (2, 0))


class ReadOnlyTests(unittest.TestCase):
	def test_package_never_sends_anything_but_get_to_an_agent(self):
		source = (Path(__file__).resolve().parents[1] / "foames_mtconnect" / "agent.py").read_text()
		self.assertIn('method="GET"', source)
		for verb in ("POST", "PUT", "DELETE", "PATCH"):
			self.assertNotIn(f'method="{verb}"', source)


if __name__ == "__main__":
	unittest.main()
