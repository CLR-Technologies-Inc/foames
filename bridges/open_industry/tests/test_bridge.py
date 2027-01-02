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

"""Tests for the Open Industry Project bridge. Standard library only; no simulator, asyncua,
paho-mqtt or Frappe needed.

	cd bridges/open_industry && python -m unittest discover -s tests -v

The simulator's OPC UA server and MQTT broker are stood in for by fakes that behave as its guides
describe (NodeIds ns=1;s=<name>, BadOutOfService while stopped, retained `oip/status` and
`oip/tags/...` topics). The end-to-end tests replay the synthetic capture in examples/. When the
FoaMES app is importable (run from the repository root with `PYTHONPATH=.:bridges/open_industry`),
every event is also passed through FoaMES's own `normalise_event`.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import io
import json
import os
import signal
import sys
import tempfile
import threading
import time as time_module
import unittest
import urllib.request
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import ClassVar
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from foames_open_industry import __main__ as cli_module
from foames_open_industry import config as config_module
from foames_open_industry import sender as sender_module
from foames_open_industry.__main__ import main
from foames_open_industry.mapping import Mapper, MappingError, Snapshot, load_tag_map
from foames_open_industry.sender import SendError, WebhookSender, post_topology, sign
from foames_open_industry.sources import (
	MqttSource,
	OpcUaSource,
	ReplaySource,
	SourceError,
	capture_line,
	parse_payload,
	tag_of_topic,
)

EXAMPLES = ROOT / "examples"
CONFIG = EXAMPLES / "sorting-line.json"
CAPTURE = EXAMPLES / "sorting-line-capture.jsonl"
T0 = datetime(2026, 11, 30, 14, 0, tzinfo=timezone.utc)

try:  # FoaMES's own validation, when the app is on the path
	from foames.foames_mes.gateway.mapping import normalise_event
except Exception:
	normalise_event = None


def at(seconds: float) -> datetime:
	return T0 + timedelta(seconds=seconds)


def replay_events(cfg=None):
	cfg = cfg or config_module.load(str(CONFIG))
	mapper = cfg.mapper()
	events = []
	for snapshot in ReplaySource(str(CAPTURE)).snapshots():
		events.extend(mapper.events(snapshot))
	events.extend(mapper.flush())
	return events, mapper


class ConfigTests(unittest.TestCase):
	def test_examples_load(self):
		for name in ("sorting-line.json", "sorting-line-mqtt.json"):
			cfg = config_module.load(str(EXAMPLES / name))
			self.assertEqual(cfg.name, "oip-sorting-1")
			self.assertIn("Main.GapSeq", cfg.tags)

	def test_bad_entries(self):
		cases = [
			{"tag": "Main.X", "machine": "m", "type": "Count"},  # no counter
			{"tag": "Main.X", "machine": "m", "type": "State"},  # no states
			{"tag": "Main.X", "machine": "m", "type": "State", "states": {"1": "Producing"}},  # not a state
			{"tag": "Main X", "machine": "m"},  # not a variable name
			{"tag": "Main.X", "machine": "m", "type": "Count", "counter": "good", "sample_on": "Main.N"},
			{"tag": "Main.X", "machine": "m", "colour": "red"},  # unknown key
			{"tag": "Main.X"},  # no machine
		]
		for entry in cases:
			with self.subTest(entry=entry), self.assertRaises(MappingError):
				load_tag_map([entry])
		with self.assertRaises(MappingError):
			load_tag_map([{"tag": "Main.X", "machine": "m"}, {"tag": "Main.X", "machine": "m"}])

	def test_source_name_and_type(self):
		base = {"tags": [{"tag": "Main.X", "machine": "m"}]}
		with self.assertRaises(MappingError):
			config_module.from_dict({**base, "source": {"name": "has space"}})
		with self.assertRaises(MappingError):
			config_module.from_dict({**base, "source": {"name": "ok", "type": "modbus"}})
		with self.assertRaises(MappingError):
			config_module.from_dict({**base, "source": {"name": "ok", "password": "x"}})

	def test_node_map_for_the_builtin_gateway(self):
		cfg = config_module.load(str(CONFIG))
		rows = cfg.node_map()
		ids = {r["node_id"] for r in rows}
		self.assertIn("ns=1;s=Main.LineState", ids)
		self.assertIn("ns=1;s=Main.Strokes.CV", ids)
		state = next((r for r in rows if r["event_type"] == "State"), None)
		self.assertIsNotNone(state)
		self.assertEqual(
			state["state_map"],
			"0=Idle\n1=Running\n2=Down\n0.0=Idle\n1.0=Running\n2.0=Down",
			"an INT state, with the spelling a Float tag reads as",
		)
		self.assertEqual(sorted(cfg.skipped_node_map), ["Main.JamAlarm", "Main.LastGap"])
		self.assertTrue(all(r["source"] == "OPC UA" for r in rows))

	def test_node_map_bool_state_and_any_scale(self):
		cfg = config_module.from_dict(
			{
				"source": {"name": "s"},
				"tags": [
					{
						"tag": "Main.Run",
						"machine": "m",
						"type": "State",
						"states": {"1": "Running", "0": "Idle"},
					},
					{"tag": "Main.T", "machine": "m", "scale": 1.0000000005},
					{"tag": "Main.U", "machine": "m", "scale": 1, "offset": 0},
				],
			}
		)
		rows = {r["node_id"]: r for r in cfg.node_map()}
		state_map = dict(line.split("=") for line in rows["ns=1;s=Main.Run"]["state_map"].splitlines())
		self.assertEqual(
			(state_map["True"], state_map["False"]), ("Running", "Idle"), "str(bool) in the gateway"
		)
		self.assertEqual(cfg.skipped_node_map, ["Main.T"], "any scale at all is left out")
		self.assertIn("ns=1;s=Main.U", rows)

	def test_config_errors_are_reported_by_check(self):
		base = {"source": {"name": "s"}, "tags": [{"tag": "Main.X", "machine": "m"}]}
		for bad in (
			{"on_stop": "Pause"},
			{"poll_seconds": None},
			{"poll_seconds": "fast"},
			{"poll_seconds": 0},
		):
			with self.subTest(bad=bad), self.assertRaises(MappingError):
				config_module.from_dict({**base, **bad})
		self.assertIsNone(config_module.from_dict({**base, "on_stop": None}).on_stop)

	def test_mqtt_prefix_is_one_spelling(self):
		cfg = config_module.from_dict(
			{
				"source": {"name": "s", "type": "mqtt", "prefix": "/oip/"},
				"tags": [{"tag": "Main.X", "machine": "m"}],
			}
		)
		topics = [a["attributes"].get("topic") for a in cfg.topology_report()["assets"]]
		self.assertIn("oip/tags/Main/X", topics)
		self.assertEqual(cfg.build_source(client=FakeMqttClient([])).prefix, "oip")

	def test_topology_report_reads_only(self):
		cfg = config_module.load(str(CONFIG))
		report = cfg.topology_report(tenant="Plant A")
		self.assertEqual(report["provider"], "open-industry-oip-sorting-1")
		self.assertFalse(report["retire_missing"], "retiring is asked for, never assumed")
		self.assertTrue(cfg.topology_report(retire_missing=True)["retire_missing"])
		kinds = {a["asset_id"]: a["kind"] for a in report["assets"]}
		self.assertEqual(kinds["connector:oip:oip-sorting-1"], "Connector")
		self.assertEqual(kinds["signal:oip:oip-sorting-1:Main.GoodOut"], "Signal")
		self.assertTrue(all(b["direction"] == "Read" for b in report["bindings"]))
		self.assertIn("machine:oip-diverter-1", {b["physical_asset"] for b in report["bindings"]})
		self.assertTrue(all(link["link_type"] == "Data Flow" for link in report["links"]))


class MapperTests(unittest.TestCase):
	@staticmethod
	def mapper(entries, **kw):
		return Mapper("test-sim", load_tag_map(entries), **kw)

	def test_nothing_while_stopped_and_unknown_once_on_stop(self):
		m = self.mapper(
			[{"tag": "Main.S", "machine": "m", "type": "State", "states": {"0": "Idle", "1": "Running"}}]
		)
		self.assertEqual(m.events(Snapshot(at(0), "stopped", {})), [])
		first = m.events(Snapshot(at(1), "running", {"Main.S": 1}))
		self.assertEqual([e["state"] for e in first], ["Running"])
		self.assertEqual(m.events(Snapshot(at(2), "running", {"Main.S": 1})), [])
		stop = m.events(Snapshot(at(3), "stopped", {}))
		self.assertEqual([e["state"] for e in stop], ["Unknown"])
		self.assertEqual(stop[0]["provenance"]["simulator"], "stopped")
		self.assertEqual(m.events(Snapshot(at(4), "offline", {})), [])
		again = m.events(Snapshot(at(5), "running", {"Main.S": 1}))
		self.assertEqual([e["state"] for e in again], ["Running"], "re-sent after Play")

	def test_no_unknown_when_disabled(self):
		m = self.mapper(
			[{"tag": "Main.S", "machine": "m", "type": "State", "states": {"1": "Running"}}], on_stop=None
		)
		m.events(Snapshot(at(0), "running", {"Main.S": 1}))
		self.assertEqual(m.events(Snapshot(at(1), "stopped", {})), [])

	def test_state_not_in_map_is_skipped_not_guessed(self):
		m = self.mapper([{"tag": "Main.S", "machine": "m", "type": "State", "states": {"1": "Running"}}])
		self.assertEqual(m.events(Snapshot(at(0), "running", {"Main.S": 7})), [])
		self.assertTrue(any("not in the states map" in n for n in m.notes))

	def test_bool_state_keys(self):
		m = self.mapper(
			[
				{
					"tag": "Main.Run",
					"machine": "m",
					"type": "State",
					"states": {"true": "Running", "false": "Idle"},
				}
			]
		)
		self.assertEqual(m.events(Snapshot(at(0), "running", {"Main.Run": True}))[0]["state"], "Running")
		self.assertEqual(m.events(Snapshot(at(1), "running", {"Main.Run": False}))[0]["state"], "Idle")

	def test_bad_value_is_sent_again_once_good(self):
		m = self.mapper([{"tag": "Main.C", "machine": "m", "type": "Count", "counter": "good"}])
		self.assertEqual(len(m.events(Snapshot(at(0), "running", {"Main.C": 5}))), 1)
		self.assertEqual(m.events(Snapshot(at(1), "running", {"Main.C": None})), [])
		self.assertEqual(len(m.events(Snapshot(at(2), "running", {"Main.C": 5}))), 1)

	def test_count_reset_is_reported(self):
		m = self.mapper([{"tag": "Main.C", "machine": "m", "type": "Count", "counter": "good"}])
		m.events(Snapshot(at(0), "running", {"Main.C": 40}))
		m.events(Snapshot(at(1), "stopped", {}))
		events = m.events(Snapshot(at(2), "running", {"Main.C": 0}))
		self.assertEqual(events[0]["value"], 0, "sent as it is; FoaMES counts a drop as zero")
		self.assertTrue(any("went down from 40 to 0" in n for n in m.notes))

	def test_alarm_on_rising_edge_only(self):
		m = self.mapper([{"tag": "Main.Jam", "machine": "m", "type": "Alarm", "text": "jam"}])
		seq = [False, True, True, False, True]
		sent = [len(m.events(Snapshot(at(i), "running", {"Main.Jam": v}))) for i, v in enumerate(seq)]
		self.assertEqual(sent, [0, 1, 0, 0, 1])

	def test_alarm_survives_a_bad_read(self):
		m = self.mapper([{"tag": "Main.Jam", "machine": "m", "type": "Alarm", "text": "jam"}])
		seq = [True, None, True, False, True]
		sent = [len(m.events(Snapshot(at(i), "running", {"Main.Jam": v}))) for i, v in enumerate(seq)]
		self.assertEqual(sent, [1, 0, 0, 0, 1])

	def test_non_finite_reading_is_skipped(self):
		m = self.mapper(
			[
				{"tag": "Main.Big", "machine": "m", "scale": 1e308},
				{"tag": "Main.C", "machine": "m", "type": "Count", "counter": "good"},
			]
		)
		events = m.events(Snapshot(at(0), "running", {"Main.Big": 2, "Main.C": 3}))
		self.assertEqual([e.get("counter") for e in events], ["good"], "the finite reading still goes")
		self.assertTrue(any("not a finite number" in n for n in m.notes))
		json.dumps(events, allow_nan=False)

	def test_sampled_unreadable_count_keeps_the_held_value(self):
		m = self.mapper([{"tag": "Main.G", "machine": "m", "sample_on": "Main.N"}])
		out = []
		for i, (g, n) in enumerate([(1.0, 0), (60.0, 1), (2.0, None), (2.0, 2)]):
			out += m.events(Snapshot(at(i), "running", {"Main.G": g, "Main.N": n}))
		out += m.flush()
		self.assertEqual(
			[(e["value"], e["timestamp"][-10:]) for e in out], [(60.0, "00:01.000Z"), (2.0, "00:03.000Z")]
		)

	def test_scale_and_measurement_name(self):
		m = self.mapper([{"tag": "Main.LastGap", "machine": "m", "scale": 0.001}])
		event = m.events(Snapshot(at(0), "running", {"Main.LastGap": 2000.0}))[0]
		self.assertEqual((event["name"], event["value"]), ("LastGap", 2.0))

	def test_sampled_value_arriving_late(self):
		m = self.mapper([{"tag": "Main.G", "machine": "m", "sample_on": "Main.N"}])
		self.assertEqual(m.events(Snapshot(at(0), "running", {"Main.G": 2.0, "Main.N": 0})), [])
		# the count arrives before the value it goes with
		self.assertEqual(m.events(Snapshot(at(1), "running", {"Main.G": 2.0, "Main.N": 1})), [])
		event = m.events(Snapshot(at(2), "running", {"Main.G": 2.5, "Main.N": 1}))
		self.assertEqual([e["value"] for e in event], [2.5])
		self.assertEqual(event[0]["timestamp"], "2026-11-30T14:00:01.000Z")

	def test_sampled_equal_values_both_sent(self):
		m = self.mapper([{"tag": "Main.G", "machine": "m", "sample_on": "Main.N"}])
		out = []
		for i, (g, n) in enumerate([(2.0, 0), (2.0, 1), (2.0, 1), (2.0, 2), (2.0, 2)]):
			out += m.events(Snapshot(at(i), "running", {"Main.G": g, "Main.N": n}))
		self.assertEqual([e["value"] for e in out], [2.0, 2.0])

	def test_sampled_consecutive_items_keep_their_own_values(self):
		m = self.mapper([{"tag": "Main.G", "machine": "m", "sample_on": "Main.N"}])
		out = []
		for i, (g, n) in enumerate([(1.0, 0), (60.0, 1), (2.0, 2)]):
			out += m.events(Snapshot(at(i), "running", {"Main.G": g, "Main.N": n}))
		out += m.flush()
		self.assertEqual([e["value"] for e in out], [60.0, 2.0])

	def test_message(self):
		m = self.mapper([{"tag": "Main.Recipe", "machine": "m", "type": "Message"}])
		self.assertEqual(
			m.events(Snapshot(at(0), "running", {"Main.Recipe": "Mixed boxes"}))[0]["text"], "Mixed boxes"
		)


class ReplayTests(unittest.TestCase):
	def test_end_to_end_capture(self):
		events, mapper = replay_events()
		by = {}
		for e in events:
			by.setdefault(
				(e["machine"], e["type"], e.get("counter") or e.get("name") or e.get("state")), []
			).append(e)
		states = [e["state"] for e in events if e["type"] == "State"]
		self.assertEqual(states, ["Running", "Down", "Running", "Unknown", "Running"])
		self.assertEqual(len(by[("oip-conveyor-1", "Alarm", None)]), 1)
		gaps = [e["value"] for e in by[("oip-conveyor-1", "Measurement", "box_gap_s")]]
		self.assertGreater(max(gaps), 50, "the jam shows as one long gap")
		self.assertTrue(all(1.5 < g < 3.0 for g in gaps if g < 50), gaps)
		self.assertGreater(len(by[("oip-diverter-1", "Count", "strokes")]), 20)
		# no event falls while the simulator was stopped (other than the Unknown at Stop)
		for e in events:
			stamp = e["timestamp"]
			if e["type"] != "State":
				self.assertFalse(
					stamp < "2026-11-30T14:00:05" or "2026-11-30T14:11:00" <= stamp < "2026-11-30T14:11:20", e
				)
		self.assertTrue(any("went down" in n for n in mapper.notes))

	def test_ids_unique_and_stable(self):
		first, _ = replay_events()
		second, _ = replay_events()
		ids = [e["id"] for e in first]
		self.assertEqual(len(ids), len(set(ids)))
		self.assertEqual(
			ids, [e["id"] for e in second], "a replay gives the same ids, so FoaMES drops repeats"
		)

	@staticmethod
	@unittest.skipIf(normalise_event is None, "the FoaMES app is not importable")
	def test_events_pass_foames_validation():
		events, _ = replay_events()
		for e in events:
			normalise_event(e, source="Webhook")

	def test_capture_round_trip(self):
		snaps = [
			Snapshot(at(0), "running", {"Main.A": 1, "Main.B": True}),
			Snapshot(at(1), "running", {"Main.A": 2, "Main.B": True}),
			Snapshot(at(2), "stopped", {}),
		]
		previous, lines = None, []
		for s in snaps:
			line, previous = capture_line(s, previous)
			lines.append(line)
		self.assertEqual(json.loads(lines[1])["values"], {"Main.A": 2})
		path = Path(self._tmp()) / "c.jsonl"
		path.write_text("\n".join(lines) + "\n")
		back = list(ReplaySource(str(path)).snapshots())
		self.assertEqual(back[1].values, {"Main.A": 2, "Main.B": True})
		self.assertEqual((back[2].status, back[2].values), ("stopped", {}))

	def _tmp(self):
		d = tempfile.mkdtemp()
		self.addCleanup(__import__("shutil").rmtree, d)
		return d

	def test_bad_capture_line(self):
		path = Path(self._tmp()) / "bad.jsonl"
		path.write_text('{"status": "running"}\n')
		with self.assertRaises(SourceError):
			list(ReplaySource(str(path)).snapshots())
		for bad in ("42", "null", "[1]"):
			path.write_text(f'{{"t": "2026-11-30T14:00:00Z", "values": {bad}}}\n')
			with self.assertRaises(SourceError):
				list(ReplaySource(str(path)).snapshots())
		path.write_text('{"t": "2026-11-30T14:00:00Z"}\n')
		self.assertEqual([s.values for s in ReplaySource(str(path)).snapshots()], [{}])

	def test_replay_forgets_values_after_a_stop(self):
		path = Path(self._tmp()) / "stop.jsonl"
		path.write_text(
			'{"t":"2026-11-30T14:00:00Z","status":"running","values":{"Main.N":40}}\n'
			'{"t":"2026-11-30T14:00:01Z","status":"offline"}\n'
			'{"t":"2026-11-30T14:00:02Z","status":"running","values":{"Main.X":1}}\n'
			'{"t":"2026-11-30T14:00:03Z","status":"running"}\n'
		)
		values = [s.values for s in ReplaySource(str(path)).snapshots()]
		self.assertEqual(values, [{"Main.N": 40}, {}, {"Main.X": 1}, {"Main.X": 1}])


class FakeMqttClient:
	def __init__(self, retained):
		self.retained = retained
		self.subscribed = []

	def connect_async(self, host, port, keepalive=60):
		self.address = (host, port)

	def subscribe(self, topic, qos=0):
		self.subscribed.append(topic)

	def loop_start(self):
		self.on_connect(self, None, {}, 0)
		for topic, payload in self.retained:
			if any(_matches(f, topic) for f in self.subscribed):
				self.on_message(self, None, type("M", (), {"topic": topic, "payload": payload})())

	@staticmethod
	def loop_stop():
		"""Nothing to stop: the fake delivers everything in loop_start."""

	@staticmethod
	def disconnect():
		"""Nothing to close."""

	@staticmethod
	def publish(*args, **kwargs):
		raise AssertionError("the bridge must never publish")


def _matches(pattern, topic):
	if pattern.endswith("/#"):
		return topic.startswith(pattern[:-1])
	return pattern == topic


class MqttTests(unittest.TestCase):
	RETAINED: ClassVar[list] = [
		("oip/status", b"running"),
		("oip/tags/Main/LineState", b"1"),
		("oip/tags/Main/JamAlarm", b"false"),
		("oip/tags/Main/Strokes/CV", b"12"),
		("oip/tags/Main/Other", b"x"),
		("oip/set/Main/Start", b"true"),
	]

	def test_subscribes_read_only_and_parses(self):
		client = FakeMqttClient(self.RETAINED)
		source = MqttSource(
			tags=["Main.LineState", "Main.JamAlarm", "Main.Strokes.CV"], client=client, clock=lambda: T0
		)
		snap = source.snapshot()
		self.assertEqual(client.subscribed, ["oip/status", "oip/tags/#"])
		self.assertFalse(any("/set" in t for t in client.subscribed))
		self.assertEqual(snap.status, "running")
		self.assertEqual(
			snap.values, {"Main.LineState": 1.0, "Main.JamAlarm": False, "Main.Strokes.CV": 12.0}
		)
		source.close()

	def test_stopped_gives_no_values(self):
		client = FakeMqttClient([("oip/status", b"stopped"), ("oip/tags/Main/LineState", b"1")])
		snap = MqttSource(client=client, clock=lambda: T0).snapshot()
		self.assertEqual((snap.status, snap.values), ("stopped", {}))

	def test_values_forgotten_on_disconnect(self):
		client = FakeMqttClient(self.RETAINED)
		source = MqttSource(tags=["Main.Strokes.CV"], client=client, clock=lambda: T0)
		self.assertEqual(source.snapshot().values, {"Main.Strokes.CV": 12.0})
		client.on_disconnect(client, None, 0)
		source.on_message("oip/status", b"running")  # the new connection's status comes first
		self.assertEqual(source.snapshot().values, {}, "no stale count from the last connection")
		source.close()

	def test_password_only_over_tls_or_locally(self):
		with self.assertRaises(SourceError):
			MqttSource("mqtt://broker.example.com:1883", username="u", password="p")
		MqttSource("mqtts://broker.example.com:8883", username="u", password="p")
		MqttSource("mqtt://broker.example.com:1883", username="u", password="p", tls=True)
		MqttSource("mqtt://127.0.0.1:1883", username="u", password="p")
		MqttSource("mqtt://[::1]:1883", username="u", password="p")
		MqttSource("mqtt://broker.example.com:1883")
		with self.assertRaises(SourceError, msg="a DNS name is not a loopback address"):
			MqttSource("mqtt://127.example.com:1883", username="u", password="p")
		with (
			mock.patch.dict("os.environ", {"mqtt_proxy": "socks5://proxy.example.com:1080", "no_proxy": ""}),
			self.assertRaises(SourceError, msg="not through a proxy"),
		):
			MqttSource("mqtt://127.0.0.1:1883", username="u", password="p")

	def test_capture_keeps_microseconds(self):
		when = T0 + timedelta(microseconds=125250)
		line, _ = capture_line(Snapshot(when, "running", {"Main.X": 1}), None)
		self.assertIn('"t":"2026-11-30T14:00:00.125250Z"', line)
		with tempfile.TemporaryDirectory() as tmp:
			path = Path(tmp) / "c.jsonl"
			path.write_text(line + "\n")
			self.assertEqual(next(iter(ReplaySource(str(path)).snapshots())).time, when)
		self.assertIn('"t":"2026-11-30T14:00:00.000Z"', capture_line(Snapshot(T0, "running", {}), None)[0])

	def test_topics_and_payloads(self):
		self.assertEqual(tag_of_topic("oip/tags/Main/T1/Q", "oip"), "Main.T1.Q")
		self.assertIsNone(tag_of_topic("oip/set/Main/Start", "oip"))
		self.assertEqual(parse_payload(b"true"), True)
		self.assertEqual(parse_payload(b"12.5"), 12.5)
		self.assertEqual(parse_payload(b"Mixed"), "Mixed")
		self.assertEqual(parse_payload(b"nan"), "nan")
		with self.assertRaises(SourceError):
			MqttSource("ws://127.0.0.1:9001")
		with self.assertRaises(SourceError):
			MqttSource(prefix="oip/#")


class FakeStatus:
	def __init__(self, name):
		self.name = name

	def is_good(self):
		return self.name == "Good"


class FakeNode:
	def __init__(self, server, node_id):
		self.server, self.node_id = server, node_id

	async def read_data_value(self, raise_on_bad_status=True):
		self.server.reads.append(self.node_id)
		if self.server.fail:
			raise ConnectionError("gone")
		name = self.node_id.split(";s=", 1)[1]
		if name in self.server.missing:
			return type("DV", (), {"StatusCode": FakeStatus("BadNodeIdUnknown"), "Value": None})()
		if not self.server.running:
			return type("DV", (), {"StatusCode": FakeStatus("BadOutOfService"), "Value": None})()
		value = type("V", (), {"Value": self.server.values[name]})()
		return type("DV", (), {"StatusCode": FakeStatus("Good"), "Value": value})()

	async def write_value(self, *args, **kwargs):
		raise AssertionError("the bridge must never write")


class FakeOpcServer:
	def __init__(self):
		self.running, self.fail, self.reads, self.connects = True, False, [], 0
		self.missing = set()
		self.values = {"Main.LineState": 1, "Main.GoodOut": 7}

	def factory(self, endpoint):
		server = self

		class Client:
			async def connect(self):
				server.connects += 1
				server.endpoint = endpoint

			async def disconnect(self):
				pass

			@staticmethod
			def get_node(node_id):
				return FakeNode(server, node_id)

		return Client()


class OpcUaTests(unittest.TestCase):
	def test_reads_running_stopped_offline(self):
		server = FakeOpcServer()
		source = OpcUaSource(
			tags=["Main.LineState", "Main.GoodOut"], client_factory=server.factory, clock=lambda: T0
		)

		async def scenario():
			running = await source.snapshot()
			server.running = False
			stopped = await source.snapshot()
			server.fail = True
			offline = await source.snapshot()
			server.fail, server.running = False, True
			back = await source.snapshot()
			await source.close()
			return running, stopped, offline, back

		running, stopped, offline, back = asyncio.run(scenario())
		self.assertEqual(server.endpoint, "opc.tcp://127.0.0.1:4843")
		self.assertEqual(
			(running.status, running.values), ("running", {"Main.LineState": 1, "Main.GoodOut": 7})
		)
		self.assertEqual((stopped.status, stopped.values), ("stopped", {}))
		self.assertEqual(offline.status, "offline")
		self.assertEqual(back.status, "running")
		self.assertEqual(server.connects, 2, "reconnects after the server went away")
		self.assertIn("ns=1;s=Main.GoodOut", server.reads)

	def test_a_missing_tag_does_not_hide_a_stop(self):
		server = FakeOpcServer()
		server.missing = {"Main.Typo"}
		source = OpcUaSource(
			tags=["Main.LineState", "Main.Typo"], client_factory=server.factory, clock=lambda: T0
		)

		async def scenario():
			running = await source.snapshot()
			server.running = False
			stopped = await source.snapshot()
			await source.close()
			return running, stopped

		with self.assertLogs("foames_open_industry", level="WARNING"):
			running, stopped = asyncio.run(scenario())
		self.assertEqual(running.status, "running")
		self.assertEqual(running.values, {"Main.LineState": 1, "Main.Typo": None})
		self.assertEqual((stopped.status, stopped.values), ("stopped", {}))

	def test_endpoint_must_be_opc_tcp(self):
		with self.assertRaises(SourceError):
			OpcUaSource("http://127.0.0.1:4843")


class ReadOnlyTests(unittest.TestCase):
	def test_no_write_calls_in_the_bridge(self):
		forbidden = ("write_value", "write_values", "set_value", "write_attribute", ".publish(", "/set/")
		for path in (ROOT / "foames_open_industry").glob("*.py"):
			text = path.read_text()
			for word in forbidden:
				if word == "/set/":
					# documentation may name the topic the bridge stays away from; code may not use it
					code = [l for l in text.splitlines() if "/set" in l and ("subscribe(" in l or 'f"' in l)]
					self.assertEqual(code, [], path.name)
					continue
				self.assertNotIn(word, text, f"{path.name} mentions {word}")


class SenderAndCliTests(unittest.TestCase):
	def test_sign_and_send(self):
		posted = []

		class Response(io.BytesIO):
			def __enter__(self):
				return self

			def __exit__(self, *a):
				return False

		def opener(request, timeout=30):
			posted.append(request)
			body = json.loads(request.data)
			return Response(
				json.dumps(
					{"message": {"accepted": [e["id"] for e in body["events"]], "rejected": []}}
				).encode()
			)

		sender = WebhookSender("https://mes.example.com", "s3cret", opener=opener, clock=lambda: 1700000000)
		events, _ = replay_events()
		result = sender.send(events[:5])
		self.assertEqual(len(result["accepted"]), 5)
		request = posted[0]
		self.assertTrue(request.full_url.endswith("/api/method/foames.foames_mes.api.ingest_machine_events"))
		expected = hmac.new(b"s3cret", b"1700000000." + request.data, hashlib.sha256).hexdigest()
		self.assertEqual(request.headers["X-foames-signature"], expected)
		self.assertEqual(sign("s3cret", 1700000000, request.data), expected)

		def topology_opener(request, timeout=30):
			posted.append(request)
			return Response(b'{"message": {"inserted": 3, "rejected": []}}')

		cfg = config_module.load(str(CONFIG))
		answer = post_topology(
			cfg.topology_report(), "https://mes.example.com", "k", "s", opener=topology_opener
		)
		self.assertEqual(answer, {"inserted": 3, "rejected": []})
		self.assertEqual(posted[-1].headers["Authorization"], "token k:s")
		for body in (
			b'{"message": {}}',
			b'{"message": {"rejected": 42}}',
			b'{"message": {"rejected": ["x"]}}',
		):
			with self.subTest(body=body), self.assertRaises(SendError):
				post_topology(
					cfg.topology_report(),
					"https://mes.example.com",
					"k",
					"s",
					opener=lambda r, timeout=30, b=body: Response(b),
				)

	def test_sites_must_be_https_or_this_computer(self):
		for site in ("http://mes.example.com", "ftp://mes.example.com", "mes.example.com", ""):
			with self.subTest(site=site), self.assertRaises(SendError):
				WebhookSender(site, "s")
			with self.subTest(site=site), self.assertRaises(SendError):
				post_topology({}, site, "k", "s")
		for site in ("https://mes.example.com", "http://127.0.0.1:8000", "http://localhost:8000"):
			WebhookSender(site, "s")

	def test_no_redirects_and_answers_checked(self):
		hits = []

		class Handler(BaseHTTPRequestHandler):
			def do_POST(self):
				hits.append((self.path, self.headers.get("Authorization")))
				if self.path.startswith("/api/"):
					self.send_response(302)
					self.send_header("Location", "/elsewhere")
					self.end_headers()
					return
				self.send_response(200)
				self.end_headers()

			@staticmethod
			def log_message(*args):
				"""Keep the test output quiet."""

		server = HTTPServer(("127.0.0.1", 0), Handler)
		threading.Thread(target=server.serve_forever, daemon=True).start()
		try:
			site = f"http://127.0.0.1:{server.server_port}"
			with self.assertRaises(SendError) as caught:
				post_topology({"provider": "p"}, site, "k", "s")
			self.assertIn("redirected", str(caught.exception))
			self.assertEqual([h[0] for h in hits], ["/api/method/foames.foames_topology.api.ingest"])
		finally:
			server.shutdown()
			server.server_close()

		class Response(io.BytesIO):
			def __enter__(self):
				return self

			def __exit__(self, *a):
				return False

		for body in (b"<html>proxy login</html>", b"", b"[]", b'{"message": {"something": 1}}'):
			with self.subTest(body=body), self.assertRaises(SendError):
				WebhookSender(
					"https://mes.example.com", "s", opener=lambda r, timeout=30, b=body: Response(b)
				).send([{"id": "x"}])

	def test_cli_exit_status_for_rejections(self):
		class Response(io.BytesIO):
			def __enter__(self):
				return self

			def __exit__(self, *a):
				return False

		def answer(reason):
			def opener(request, timeout=30):
				events = json.loads(request.data)["events"]
				rejected = [{"event": e, "reason": reason} for e in events[:1]]
				accepted = [e["id"] for e in events[1:]]
				return Response(
					json.dumps({"message": {"accepted": accepted, "rejected": rejected}}).encode()
				)

			return opener

		args = [
			"replay",
			"--config",
			str(CONFIG),
			"--capture",
			str(CAPTURE),
			"--site",
			"https://mes.example.com",
		]
		for reason, code in (("duplicate event id", 0), ("unknown machine", 1)):
			with (
				self.subTest(reason=reason),
				mock.patch.dict("os.environ", {"FOAMES_WEBHOOK_SECRET": "s"}),
				mock.patch.object(sender_module._OPENER, "open", answer(reason)),
				redirect_stderr(io.StringIO()),
				self.assertLogs("foames_open_industry", level="INFO"),
			):
				self.assertEqual(main(args), code)

	def test_every_event_needs_a_disposition(self):
		class Response(io.BytesIO):
			def __enter__(self):
				return self

			def __exit__(self, *a):
				return False

		bodies = (
			{"accepted": [], "rejected": []},
			{"accepted": [], "rejected": 42},
			{"accepted": [], "rejected": ["x"]},
			{"accepted": [], "rejected": [{"event": "bad", "reason": "unknown machine"}]},
		)
		for message in bodies:
			body = json.dumps({"message": message}).encode()
			with self.subTest(message=message), self.assertRaises(SendError):
				WebhookSender(
					"https://mes.example.com", "s", opener=lambda r, timeout=30, b=body: Response(b)
				).send([{"id": "x"}])

	def test_local_http_goes_round_any_proxy(self):
		self.assertEqual(
			sender_module._default_open("http://127.0.0.1:8000"), sender_module._LOCAL_OPENER.open
		)
		self.assertEqual(sender_module._default_open("https://mes.example.com"), sender_module._OPENER.open)
		with mock.patch.dict("os.environ", {"http_proxy": "http://proxy.example.com:3128", "no_proxy": ""}):
			local = urllib.request.build_opener(urllib.request.ProxyHandler({}), sender_module._NoRedirect)
			remote = urllib.request.build_opener(sender_module._NoRedirect)
		names = [type(h).__name__ for h in local.handlers]
		self.assertNotIn("ProxyHandler", names, "an empty ProxyHandler stands in for the environment's")
		self.assertIn("ProxyHandler", [type(h).__name__ for h in remote.handlers])
		self.assertIn("_NoRedirect", names)
		self.assertNotIn("ProxyHandler", [type(h).__name__ for h in sender_module._LOCAL_OPENER.handlers])

	def test_ctrl_c_stops_an_opcua_post_at_once(self):
		"""asyncio.run would defer Ctrl+C to the next await; a post must stop where it is."""

		class Source:
			async def snapshot(self):
				return Snapshot(datetime(2026, 11, 30, tzinfo=timezone.utc), "running", {})

			async def close(self):
				reached.append("closed")

		reached = []

		def post(_snapshot):
			os.kill(os.getpid(), signal.SIGINT)
			time_module.sleep(0.5)  # a retry wait inside the synchronous post
			reached.append("post went on")

		cfg = mock.Mock(type="opcua", poll_seconds=0.01, build_source=Source)
		with self.assertRaises(KeyboardInterrupt):
			cli_module._follow(cfg, post, lambda: False)
		self.assertEqual(reached, ["closed"])

	def test_ctrl_c_during_a_retry_wait_fails_the_run(self):
		"""Ctrl+C in a post's retry wait: exit 1, source closed, nothing held is flushed."""
		reached = []

		class Source:
			async def snapshot(self):
				return Snapshot(datetime(2026, 11, 30, tzinfo=timezone.utc), "running", {})

			async def close(self):
				reached.append("closed")

		class Sender:
			@staticmethod
			def send(events):
				threading.Timer(0.1, os.kill, (os.getpid(), signal.SIGINT)).start()
				time_module.sleep(1)  # the retry wait the Ctrl+C lands in
				reached.append("post went on")
				return {"accepted": events, "rejected": []}

		mapper = mock.Mock()
		mapper.events.return_value = [{"id": "e1"}]
		mapper.notes = []
		cfg = mock.Mock(type="opcua", poll_seconds=0.01, build_source=Source)
		cfg.mapper.return_value = mapper
		args = mock.Mock(duration=None)
		with (
			mock.patch.object(cli_module, "_sender", return_value=Sender()),
			self.assertLogs("foames_open_industry", "ERROR"),
		):
			status = cli_module.cmd_run(cfg, args)
		self.assertEqual(status, 1)
		self.assertEqual(reached, ["closed"])
		mapper.flush.assert_not_called()

	def test_topology_exit_status_for_rejections(self):
		args = ["topology", "--config", str(CONFIG), "--site", "https://mes.example.com"]
		env = {"FOAMES_API_KEY": "k", "FOAMES_API_SECRET": "s"}
		for result, code in (({"accepted": ["a"], "rejected": []}, 0), ({"rejected": [{"x": 1}]}, 1)):
			with (
				self.subTest(result=result),
				mock.patch.dict("os.environ", env),
				mock.patch.object(cli_module, "post_topology", return_value=result),
				redirect_stdout(io.StringIO()),
			):
				self.assertEqual(main(args), code)

	def test_cli_duration_must_be_positive(self):
		for value in ("0", "-5", "nan", "inf", "soon"):
			with self.subTest(value=value), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
				main(["capture", "--config", str(CONFIG), "--out", "x.jsonl", "--duration", value])

	def test_cli_missing_capture_is_an_error_not_a_traceback(self):
		with redirect_stderr(io.StringIO()) as err:
			code = main(
				["replay", "--config", str(CONFIG), "--capture", str(EXAMPLES / "missing.jsonl"), "--dry-run"]
			)
		self.assertEqual(code, 2)
		self.assertIn("cannot read the capture", err.getvalue())

	def test_cli_replay_dry_run(self):
		out, err = io.StringIO(), io.StringIO()
		with redirect_stdout(out), redirect_stderr(err):
			code = main(["replay", "--config", str(CONFIG), "--capture", str(CAPTURE), "--dry-run"])
		self.assertEqual(code, 0)
		lines = out.getvalue().splitlines()
		self.assertGreater(len(lines), 500)
		self.assertEqual(json.loads(lines[0])["state"], "Running")

	def test_cli_check_node_map_topology(self):
		for command in (["check"], ["node-map"], ["topology", "--dry-run"]):
			out = io.StringIO()
			with redirect_stdout(out), redirect_stderr(io.StringIO()):
				self.assertEqual(main([*command, "--config", str(CONFIG)]), 0)
			self.assertTrue(out.getvalue())

	def test_cli_bad_config(self):
		with redirect_stderr(io.StringIO()):
			self.assertEqual(main(["check", "--config", str(EXAMPLES / "missing.json")]), 2)

	def test_capture_example_is_reproducible(self):
		sys.path.insert(0, str(EXAMPLES))
		try:
			import make_capture
		finally:
			sys.path.remove(str(EXAMPLES))
		out = io.StringIO()
		make_capture.main(out)
		self.assertEqual(out.getvalue(), CAPTURE.read_text(), "run examples/make_capture.py again")


if __name__ == "__main__":
	unittest.main()
