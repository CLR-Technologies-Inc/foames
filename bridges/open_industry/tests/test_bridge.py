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
import io
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import ClassVar

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from foames_open_industry import config as config_module
from foames_open_industry.__main__ import main
from foames_open_industry.mapping import Mapper, MappingError, Snapshot, load_tag_map
from foames_open_industry.sender import WebhookSender, post_topology, sign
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
		self.assertEqual(state["state_map"], "0=Idle\n1=Running\n2=Down")
		self.assertEqual(sorted(cfg.skipped_node_map), ["Main.JamAlarm", "Main.LastGap"])
		self.assertTrue(all(r["source"] == "OPC UA" for r in rows))

	def test_topology_report_reads_only(self):
		cfg = config_module.load(str(CONFIG))
		report = cfg.topology_report(tenant="Plant A")
		self.assertEqual(report["provider"], "open-industry-oip-sorting-1")
		self.assertTrue(report["retire_missing"])
		kinds = {a["asset_id"]: a["kind"] for a in report["assets"]}
		self.assertEqual(kinds["connector:oip:oip-sorting-1"], "Connector")
		self.assertEqual(kinds["signal:oip:oip-sorting-1:Main.GoodOut"], "Signal")
		self.assertTrue(all(b["direction"] == "Read" for b in report["bindings"]))
		self.assertIn("machine:oip-diverter-1", {b["physical_asset"] for b in report["bindings"]})
		self.assertTrue(all(link["link_type"] == "Data Flow" for link in report["links"]))


class MapperTests(unittest.TestCase):
	def mapper(self, entries, **kw):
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

	@unittest.skipIf(normalise_event is None, "the FoaMES app is not importable")
	def test_events_pass_foames_validation(self):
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
		import tempfile

		d = tempfile.mkdtemp()
		self.addCleanup(__import__("shutil").rmtree, d)
		return d

	def test_bad_capture_line(self):
		path = Path(self._tmp()) / "bad.jsonl"
		path.write_text('{"status": "running"}\n')
		with self.assertRaises(SourceError):
			list(ReplaySource(str(path)).snapshots())


class FakeMqttClient:
	def __init__(self, retained):
		self.retained = retained
		self.subscribed = []

	def connect(self, host, port, keepalive=60):
		self.address = (host, port)

	def subscribe(self, topic, qos=0):
		self.subscribed.append(topic)

	def loop_start(self):
		self.on_connect(self, None, {}, 0)
		for topic, payload in self.retained:
			if any(_matches(f, topic) for f in self.subscribed):
				self.on_message(self, None, type("M", (), {"topic": topic, "payload": payload})())

	def loop_stop(self):
		"""Nothing to stop: the fake delivers everything in loop_start."""

	def disconnect(self):
		"""Nothing to close."""

	def publish(self, *args, **kwargs):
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

			def get_node(self, node_id):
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
		self.assertEqual(request.headers["X-foames-signature"], sign("s3cret", "1700000000", request.data))

		def topology_opener(request, timeout=30):
			posted.append(request)
			return Response(b'{"message": {"created": 3}}')

		cfg = config_module.load(str(CONFIG))
		answer = post_topology(
			cfg.topology_report(), "https://mes.example.com", "k", "s", opener=topology_opener
		)
		self.assertEqual(answer, {"created": 3})
		self.assertEqual(posted[-1].headers["Authorization"], "token k:s")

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
