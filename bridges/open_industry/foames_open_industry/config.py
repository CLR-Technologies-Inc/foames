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

"""The bridge's configuration file, and what it builds: the source, the mapper, the node map rows
for FoaMES's own OPC UA gateway and the topology report.

	{
	  "source": {"name": "oip-sorting-1", "type": "opcua", "endpoint": "opc.tcp://127.0.0.1:4843"},
	  "poll_seconds": 1,
	  "on_stop": "Unknown",
	  "tags": [{"tag": "Main.GoodOut", "machine": "oip-conveyor-1", "type": "Count", "counter": "good"}]
	}

`type` is `opcua` (with `endpoint` and an optional `namespace`, 1 by default) or `mqtt` (with
`broker`, `prefix` and an optional `username`; the password comes from FOAMES_OIP_MQTT_PASSWORD).
Secrets never go in the file.
"""

from __future__ import annotations

import json
import math
import os

from foames_open_industry.mapping import (
	MACHINE_STATES,
	Mapper,
	MappingError,
	check_source_name,
	load_tag_map,
	tags_read,
)
from foames_open_industry.sources import (
	DEFAULT_MQTT_BROKER,
	DEFAULT_MQTT_PREFIX,
	DEFAULT_OPCUA_ENDPOINT,
	MqttSource,
	OpcUaSource,
	node_id,
)

SOURCE_TYPES = ("opcua", "mqtt")
SOURCE_KEYS = {"name", "type", "endpoint", "namespace", "broker", "prefix", "username", "tls"}
TOP_KEYS = {"source", "poll_seconds", "on_stop", "tags", "$comment"}


class Config:
	def __init__(self, raw: dict):
		if not isinstance(raw, dict):
			raise MappingError("the configuration must be a JSON object")
		unknown = set(raw) - TOP_KEYS
		if unknown:
			raise MappingError(f"unknown configuration keys: {', '.join(sorted(unknown))}")
		source = raw.get("source") or {}
		unknown = set(source) - SOURCE_KEYS
		if unknown:
			raise MappingError(f"unknown source keys: {', '.join(sorted(unknown))}")
		self.source = dict(source)
		self.name = check_source_name(source.get("name") or "")
		self.type = source.get("type", "opcua")
		if self.type not in SOURCE_TYPES:
			raise MappingError(f"source type must be one of {', '.join(SOURCE_TYPES)}")
		try:
			self.poll_seconds = float(raw.get("poll_seconds", 1))
		except (TypeError, ValueError):
			raise MappingError(
				f"poll_seconds must be a number of seconds, not {raw.get('poll_seconds')!r}"
			) from None
		if not math.isfinite(self.poll_seconds) or self.poll_seconds <= 0:
			raise MappingError("poll_seconds must be more than 0")
		self.on_stop = raw.get("on_stop", "Unknown")
		if self.on_stop is not None and self.on_stop not in MACHINE_STATES:
			raise MappingError(f"on_stop must be one of {', '.join(MACHINE_STATES)} or null")
		# One spelling of the MQTT prefix, for reading and for the topology report alike.
		self.prefix = str(source.get("prefix") or DEFAULT_MQTT_PREFIX).strip("/") or DEFAULT_MQTT_PREFIX
		self.skipped_node_map: list[str] = []
		self.mappings = load_tag_map(raw.get("tags"))
		self.namespace = int(source.get("namespace", 1))

	def mapper(self) -> Mapper:
		return Mapper(self.name, self.mappings, on_stop=self.on_stop)

	@property
	def tags(self) -> list[str]:
		return tags_read(self.mappings)

	@property
	def endpoint(self) -> str:
		if self.type == "opcua":
			return self.source.get("endpoint") or DEFAULT_OPCUA_ENDPOINT
		return self.source.get("broker") or DEFAULT_MQTT_BROKER

	def build_source(self, **kwargs):
		if self.type == "opcua":
			return OpcUaSource(self.endpoint, tags=self.tags, namespace=self.namespace, **kwargs)
		return MqttSource(
			self.endpoint,
			self.prefix,
			tags=self.tags,
			username=self.source.get("username"),
			password=os.environ.get("FOAMES_OIP_MQTT_PASSWORD") or None,
			tls=bool(self.source.get("tls")),
			**kwargs,
		)

	def node_map(self) -> list[dict]:
		"""Rows for the Node Map table in FoaMES's Machine Data Settings, for reading the simulator
		with FoaMES's own OPC UA gateway instead of this bridge. Entries that the built-in gateway
		cannot express (scaled or sampled measurements, alarms on a rising edge) are left out and
		listed in `skipped_node_map`."""
		rows, self.skipped_node_map = [], []
		for m in self.mappings:
			scaled = (m.scale, m.offset) != (1, 0)  # any transform at all, however small
			if scaled or m.sample_on or m.type == "Alarm":
				self.skipped_node_map.append(m.tag)
				continue
			row = {
				"machine": m.code,
				"source": "OPC UA",
				"node_id": node_id(m.tag, self.namespace),
				"event_type": m.type,
				"name_or_counter": m.counter
				if m.type == "Count"
				else (m.measurement_name if m.type == "Measurement" else None),
			}
			if m.type == "State":
				row["state_map"] = "\n".join(f"{k}={v}" for k, v in _gateway_states(m.states).items())
			rows.append({k: v for k, v in row.items() if v is not None})
		return rows

	def topology_report(
		self, *, provider: str | None = None, tenant: str | None = None, retire_missing: bool = False
	) -> dict:
		"""A collector report for FoaMES's topology graph: the simulator's server as a Connector on
		the data layer, each mapped variable as a Signal flowing into it, bound (Read) to its
		Machine. Nothing is bound Write: the bridge never acts on the simulator.

		`retire_missing` asks FoaMES to retire what this provider reported before and no longer lists.
		It is off unless asked for, because FoaMES retires by provider: two configurations sharing a
		provider, or a report cut short, would otherwise retire each other's signals."""
		provider = provider or f"open-industry-{self.name}"
		connector = f"connector:oip:{self.name}"
		kind_label = "OPC UA server" if self.type == "opcua" else "MQTT publisher"
		assets = [
			{
				"asset_id": connector,
				"title": f"Open Industry Project simulator ({kind_label})",
				"kind": "Connector",
				"layer": "Data",
				"attributes": {"endpoint": self.endpoint, "source": self.name, "simulated": True},
			}
		]
		links, bindings, seen = [], [], set()
		for m in self.mappings:
			signal = f"signal:oip:{self.name}:{m.tag}"
			if signal not in seen:
				seen.add(signal)
				assets.append(
					{
						"asset_id": signal,
						"title": m.tag,
						"kind": "Signal",
						"layer": "Data",
						"attributes": {
							"node_id": node_id(m.tag, self.namespace) if self.type == "opcua" else None,
							"topic": f"{self.prefix}/tags/{m.tag.replace('.', '/')}"
							if self.type == "mqtt"
							else None,
							"event_type": m.type,
							"simulated": True,
						},
					}
				)
				links.append({"from_asset": signal, "to_asset": connector, "link_type": "Data Flow"})
			bindings.append(
				{
					"signal": signal,
					"physical_asset": f"machine:{m.code}",
					"direction": "Read",
					"tag": m.tag,
					"unit": m.unit,
				}
			)
		for a in assets:
			a["attributes"] = {k: v for k, v in a["attributes"].items() if v is not None}
		return {
			"provider": provider,
			"tenant": tenant,
			"assets": assets,
			"links": links,
			"bindings": [{k: v for k, v in b.items() if v is not None} for b in bindings],
			"retire_missing": bool(retire_missing),
		}


def _gateway_states(states: dict) -> dict:
	"""The states map for the built-in gateway, which looks values up as `str(value)`: a BOOL reads
	"True" or "False" there, so a map of only 1 and 0 also gets those keys, as the bridge treats
	them alike."""
	out = dict(states)
	for key, label in states.items():  # a Float tag reads "1.0" where an Int reads "1"
		if key.lstrip("-").isdigit() and f"{key}.0" not in states:
			out[f"{key}.0"] = label
	if not set(states) <= {"0", "1"}:
		return out  # not a BOOL: an INT or text state reads as itself
	for key, alias in (("1", "True"), ("0", "False")):
		if key in states and alias not in states:
			out[alias] = states[key]
	return out


def from_dict(raw: dict) -> Config:
	return Config(raw)


def load(path: str) -> Config:
	try:
		# The configuration file the operator named on the command line.
		with open(  # nosemgrep  # NOSONAR  # skipcq: PTC-W6004 -- the operator names the config file
			path, encoding="utf-8"
		) as f:
			raw = json.load(f)
	except (OSError, ValueError) as e:
		raise MappingError(f"cannot read {path}: {e}") from e
	return Config(raw)
