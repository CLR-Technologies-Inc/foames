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

"""Where snapshots come from: the simulator's OPC UA server, its MQTT publisher, or a capture file.

Every source is read-only by construction. The OPC UA source only reads values (it never calls a
write service, although the simulator lets a client write an operator's variables), and the MQTT
source only subscribes to `<prefix>/status` and `<prefix>/tags/#` (it never publishes, so it can
never reach `<prefix>/set/...`, where the simulator takes writes). A capture is a JSON Lines file.

- OPC UA needs the simulator's desktop app (a browser tab cannot listen on a port) and the
  optional `asyncua` package. The simulator's server offers only security policy None with an
  anonymous login, so keep it on loopback or a closed test network.
- MQTT works from the desktop app or a browser tab (through a broker's WebSocket listener) and
  needs the optional `paho-mqtt` package. The bridge connects to the broker over plain MQTT.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import threading
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlsplit

from foames_open_industry.mapping import OFFLINE, RUNNING, SIM_STATUSES, STOPPED, Snapshot

DEFAULT_OPCUA_ENDPOINT = "opc.tcp://127.0.0.1:4843"  # the simulator's default port, not 4840
DEFAULT_MQTT_BROKER = "mqtt://127.0.0.1:1883"
DEFAULT_MQTT_PREFIX = "oip"
LOOPBACK = ("127.0.0.1", "localhost", "::1", "[::1]")

log = logging.getLogger("foames_open_industry")


class SourceError(RuntimeError):
	pass


def now() -> datetime:
	return datetime.now(timezone.utc)


def parse_payload(payload: bytes | str):
	"""A value as the simulator publishes it over MQTT: `true`/`false`, a decimal number, or text."""
	text = payload.decode("utf-8", errors="replace") if isinstance(payload, bytes) else str(payload)
	if text == "true":
		return True
	if text == "false":
		return False
	try:
		number = float(text)
	except ValueError:
		return text
	return number if text.strip() == text and text not in ("nan", "inf", "-inf") else text


def tag_of_topic(topic: str, prefix: str) -> str | None:
	"""`oip/tags/Main/T1/Q` -> `Main.T1.Q`; None for a topic that is not a value under the prefix."""
	root = f"{prefix}/tags/"
	if not topic.startswith(root) or len(topic) == len(root):
		return None
	return topic[len(root) :].replace("/", ".")


def node_id(tag: str, namespace: int = 1) -> str:
	"""The simulator's NodeId for a variable: its name, in the server's own namespace (index 1)."""
	return f"ns={namespace};s={tag}"


def is_loopback_host(host: str) -> bool:
	"""True for `localhost` or a loopback IP address; a DNS name that merely starts with 127. is not."""
	host = (host or "").strip("[]")
	if host == "localhost":
		return True
	try:
		return ipaddress.ip_address(host).is_loopback
	except ValueError:
		return False


def _mqtt_proxy_applies(host: str) -> bool:
	"""True when paho-mqtt would reach `host` through a proxy named in the environment (mqtt_proxy)."""
	return bool(urllib.request.getproxies().get("mqtt")) and not urllib.request.proxy_bypass(host)


def is_loopback(url: str) -> bool:
	return is_loopback_host(urlsplit(url).hostname or "")


class MqttSource:
	"""Follows the simulator's MQTT publisher. Values and the status are retained by the broker, so
	the current ones arrive as soon as the bridge subscribes.

	`client` is a paho-mqtt Client (made here when not given); tests pass a stand-in."""

	def __init__(
		self,
		broker: str = DEFAULT_MQTT_BROKER,
		prefix: str = DEFAULT_MQTT_PREFIX,
		*,
		tags=(),
		username: str | None = None,
		password: str | None = None,
		tls: bool = False,
		client=None,
		clock=now,
	):
		url = urlsplit(broker)
		if url.scheme not in ("mqtt", "mqtts"):
			raise SourceError(f"broker must be mqtt://host:port or mqtts://host:port, not {broker!r}")
		prefix = (prefix or DEFAULT_MQTT_PREFIX).strip("/")
		if not prefix or any(c in prefix for c in "+#"):
			raise SourceError(f"topic prefix {prefix!r} must be a plain topic, without wildcards")
		self.host = url.hostname or "127.0.0.1"
		self.port = url.port or (8883 if url.scheme == "mqtts" else 1883)
		self.tls = tls or url.scheme == "mqtts"
		self.prefix = prefix
		self.tags = set(tags)
		if username and not self.tls and (not is_loopback_host(self.host) or _mqtt_proxy_applies(self.host)):
			raise SourceError(
				'an MQTT username and password go only over TLS (mqtts:// or "tls": true), '
				"or straight to a broker on this computer (not through an mqtt_proxy)"
			)
		self.username, self.password = username, password
		self._clock = clock
		self._lock = threading.Lock()
		self._values: dict = {}
		self._status = OFFLINE
		self._client = client
		self._started = False

	@property
	def subscriptions(self) -> list[str]:
		"""The only topics the bridge asks for. Nothing under `<prefix>/set` is ever subscribed or sent."""
		return [f"{self.prefix}/status", f"{self.prefix}/tags/#"]

	def on_message(self, topic: str, payload) -> None:
		if topic == f"{self.prefix}/status":
			text = payload.decode("utf-8", errors="replace") if isinstance(payload, bytes) else str(payload)
			with self._lock:
				self._status = text if text in SIM_STATUSES else OFFLINE
			return
		tag = tag_of_topic(topic, self.prefix)
		if tag is None or (self.tags and tag not in self.tags):
			return
		with self._lock:
			self._values[tag] = parse_payload(payload)

	def start(self) -> None:
		if self._started:
			return
		if self._client is None:
			self._client = _paho_client()
			if self.username:
				self._client.username_pw_set(self.username, self.password)
			if self.tls:
				self._client.tls_set()
		client = self._client

		def on_connect(c, *_rest):
			for topic in self.subscriptions:
				c.subscribe(topic, qos=0)

		def on_message(_client, _userdata, message, *_rest):
			self.on_message(message.topic, message.payload)

		def on_disconnect(*_args):
			with self._lock:
				self._status = OFFLINE
				self._values.clear()  # values come again, retained, from the next connection

		client.on_connect = on_connect
		client.on_message = on_message
		client.on_disconnect = on_disconnect
		# Connect in the background: a broker that is not up yet is retried, and reads as offline
		# until it answers.
		client.connect_async(self.host, self.port, keepalive=30)
		client.loop_start()
		self._started = True

	def snapshot(self) -> Snapshot:
		self.start()
		with self._lock:
			values = dict(self._values) if self._status == RUNNING else {}
			return Snapshot(self._clock(), self._status, values)

	def close(self) -> None:
		if self._client is not None and self._started:
			self._client.loop_stop()
			self._client.disconnect()
		self._started = False


def _paho_client():
	try:
		import paho.mqtt.client as mqtt
	except ImportError as e:
		raise SourceError("the MQTT source needs paho-mqtt: pip install 'foames-open-industry[mqtt]'") from e
	version = getattr(mqtt, "CallbackAPIVersion", None)
	return mqtt.Client(version.VERSION2) if version else mqtt.Client()


class OpcUaSource:
	"""Reads the mapped variables from the simulator's OPC UA server, one batch per snapshot.

	While the simulation is stopped every variable reads BadOutOfService; when all of them do, the
	snapshot says `stopped`. A lost connection says `offline` and is retried on the next snapshot.
	`client_factory(endpoint)` returns an asyncua Client (made here when not given); tests pass a
	stand-in. Use it with `await source.snapshot()`."""

	def __init__(
		self,
		endpoint: str = DEFAULT_OPCUA_ENDPOINT,
		*,
		tags=(),
		namespace: int = 1,
		client_factory=None,
		clock=now,
		timeout: float = 4.0,
	):
		if urlsplit(endpoint).scheme != "opc.tcp":
			raise SourceError(f"endpoint must be opc.tcp://host:port, not {endpoint!r}")
		self.endpoint = endpoint
		self.tags = list(tags)
		self.namespace = int(namespace)
		self._factory = client_factory
		self._clock = clock
		self.timeout = timeout
		self._client = None
		self._nodes = None
		self._reported: set[str] = set()

	async def _connect(self):
		if self._factory is None:
			try:
				from asyncua import Client
			except ImportError as e:
				raise SourceError(
					"the OPC UA source needs asyncua: pip install 'foames-open-industry[opcua]'"
				) from e
			self._factory = lambda endpoint: Client(url=endpoint, timeout=self.timeout)
		client = self._factory(self.endpoint)
		# The simulator offers security policy None and anonymous login only; nothing to set.
		await client.connect()
		self._client = client
		self._nodes = [client.get_node(node_id(tag, self.namespace)) for tag in self.tags]

	async def snapshot(self) -> Snapshot:
		try:
			if self._client is None:
				await self._connect()
			values, out_of_service, bad = {}, 0, 0
			for tag, node in zip(self.tags, self._nodes, strict=True):
				value, status = await _read(node)
				if status == "good":
					values[tag] = value
				else:
					values[tag] = None
					out_of_service += status == "out_of_service"
					bad += status == "bad"
					if status == "bad" and tag not in self._reported:
						self._reported.add(tag)
						log.warning(
							"%s reads a bad status: is it in the running program?",
							node_id(tag, self.namespace),
						)
		except SourceError:
			raise
		except Exception:  # NOSONAR -- any connection or protocol failure means the server is gone for now
			await self.close()
			return Snapshot(self._clock(), OFFLINE, {})
		# A tag the running program lacks reads bad, not out of service, whether or not the
		# simulation runs; leave those out so one wrong tag cannot hide a stop.
		if out_of_service and out_of_service + bad == len(self.tags):
			return Snapshot(self._clock(), STOPPED, {})
		return Snapshot(self._clock(), RUNNING, values)

	async def close(self) -> None:
		client, self._client, self._nodes = self._client, None, None
		if client is not None:
			try:
				await client.disconnect()
			except Exception:  # NOSONAR -- already gone
				pass


async def _read(node) -> tuple[object, str]:
	"""A node's value and whether it was good, out of service, or otherwise bad. Reads only."""
	try:
		data = await node.read_data_value(raise_on_bad_status=False)
	except TypeError:  # asyncua before 1.0 has no raise_on_bad_status
		try:
			data = await node.read_data_value()
		except Exception as e:  # NOSONAR -- a bad status raises in older asyncua
			return None, "out_of_service" if "BadOutOfService" in str(e) else "bad"
	code = getattr(data, "StatusCode", None) or getattr(data, "StatusCode_", None)
	if code is not None and not _is_good(code):
		name = getattr(code, "name", "") or str(code)
		return None, "out_of_service" if "OutOfService" in name else "bad"
	variant = getattr(data, "Value", None)
	return (getattr(variant, "Value", variant), "good")


def _is_good(code) -> bool:
	is_good = getattr(code, "is_good", None)
	if callable(is_good):
		return bool(is_good())
	value = getattr(code, "value", code)
	return isinstance(value, int) and (value >> 30) == 0


class ReplaySource:
	"""Replays a capture: JSON Lines, one snapshot per line, each holding only what changed:

		{"t": "2026-11-30T14:00:00.000Z", "status": "running", "values": {"Main.LineState": 1}}

	Values carry over from line to line, as retained MQTT values do. `snapshots()` yields them in
	order; `capture` writes such a file from a live source."""

	def __init__(self, path: str):
		self.path = path

	def snapshots(self):
		try:
			f = open(self.path, encoding="utf-8")  # nosemgrep  # NOSONAR -- the capture the operator named
		except OSError as e:
			raise SourceError(f"cannot read the capture {self.path}: {e.strerror or e}") from e
		with f:
			yield from self._lines(f)

	def _lines(self, f):
		values: dict = {}
		try:
			for number, line in enumerate(f, 1):
				line = line.strip()
				if not line or line.startswith("//"):
					continue
				try:
					row = json.loads(line)
					when = _parse_time(row["t"])
					status = row.get("status", RUNNING)
				except (ValueError, KeyError, TypeError) as e:
					raise SourceError(f"{self.path}:{number}: not a capture line ({e})") from e
				if status not in SIM_STATUSES:
					raise SourceError(f"{self.path}:{number}: unknown status {status!r}")
				changed = row.get("values", {})  # omitted: nothing changed; null is malformed
				if not isinstance(changed, dict):
					raise SourceError(f"{self.path}:{number}: values must be an object, not {changed!r}")
				if status != RUNNING:
					values.clear()  # as the writer does: after a stop the next line holds every value
				values.update(changed)
				yield Snapshot(when, status, dict(values) if status == RUNNING else {})
		except (OSError, UnicodeDecodeError) as e:
			raise SourceError(f"cannot read the capture {self.path}: {e}") from e


def capture_line(snapshot: Snapshot, previous: dict | None) -> tuple[str, dict]:
	"""One capture line for a snapshot, holding only what changed since `previous` values."""
	values = snapshot.values if snapshot.status == RUNNING else {}
	changed = {k: v for k, v in values.items() if previous is None or k not in previous or previous[k] != v}
	row: dict[str, object] = {
		"t": _capture_time(snapshot.time),
		"status": snapshot.status,
	}
	if changed:
		row["values"] = changed
	return json.dumps(row, separators=(",", ":")), dict(values)


def _capture_time(when: datetime) -> str:
	"""Milliseconds when that is exact, else microseconds, so a replay gives the live event ids."""
	when = when.astimezone(timezone.utc)
	spec = "milliseconds" if when.microsecond % 1000 == 0 else "microseconds"
	return when.isoformat(timespec=spec).replace("+00:00", "Z")


def _parse_time(text: str) -> datetime:
	when = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
	return when if when.tzinfo else when.replace(tzinfo=timezone.utc)
