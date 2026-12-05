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

"""Read the bridge's JSON configuration.

	{
	  "agent": "http://10.0.7.20:5000",
	  "device": "",
	  "machines": {"VMC-3Axis": "mill-1", "0a1b2c3d-uuid": "lathe-2"},
	  "execution_states": {"FEED_HOLD": "Down"},
	  "setup_modes": ["MANUAL", "MANUAL_DATA_INPUT", "EDIT"],
	  "warnings": "message",
	  "items": [{"match": "Sload", "as": "measurement", "name": "spindle_load"}],
	  "count": 1000,
	  "timeout": 10
	}

Only `agent` is required. `machines` maps an MTConnect device (by uuid or name) to the FoaMES
machine's Source ID; when it is empty, each device's name is used as the Source ID, and when it is
given, devices not in it are skipped. An agent normally needs no credentials, so the file holds
none; the FoaMES webhook secret comes from FOAMES_WEBHOOK_SECRET.
"""

from __future__ import annotations

import json
import math

from foames_mtconnect.agent import AgentClient, AgentError
from foames_mtconnect.mapping import SETUP_MODES, MappingError, item_rules
from foames_mtconnect.poller import Checkpoint, Poller

KEYS = {
	"agent",
	"device",
	"machines",
	"execution_states",
	"setup_modes",
	"warnings",
	"items",
	"count",
	"timeout",
	"ca_file",
}
_SECRET_WORDS = ("password", "secret", "token", "key")


def _number(data: dict, key: str, kind, default):
	try:
		value = kind(data.get(key, default))
	except (TypeError, ValueError):
		raise MappingError(f"{key} must be a number") from None
	if not math.isfinite(value) or value <= 0:
		raise MappingError(f"{key} must be a positive number")
	return value


def _checkpoint(path: str | None) -> Checkpoint:
	try:
		return Checkpoint(path)
	except ValueError as e:
		raise MappingError(str(e)) from e


def from_dict(data: dict, *, checkpoint: str | None = None, opener=None) -> Poller:
	if not isinstance(data, dict):
		raise MappingError("the configuration must be a JSON object")
	unknown = sorted(set(data) - KEYS)
	secrets = [k for k in unknown if any(w in k.lower() for w in _SECRET_WORDS)]
	if secrets:
		raise MappingError(f"secrets do not belong in the configuration file: {', '.join(secrets)}")
	if unknown:
		raise MappingError(f"unknown configuration keys: {', '.join(unknown)}")
	if not data.get("agent"):
		raise MappingError("the configuration needs the agent's URL as agent")
	machines = data.get("machines") or {}
	if not isinstance(machines, dict) or not all(isinstance(v, str) and v for v in machines.values()):
		raise MappingError("machines must map device names or uuids to FoaMES Source IDs")
	try:
		client = AgentClient(
			data["agent"],
			device=str(data.get("device") or ""),
			timeout=_number(data, "timeout", float, 10),
			ca_file=data.get("ca_file"),
			opener=opener,
		)
	except AgentError as e:
		raise MappingError(str(e)) from e
	options = {
		"execution_states": data.get("execution_states") or {},
		"setup_modes": tuple(data.get("setup_modes") or SETUP_MODES),
		"warnings": data.get("warnings", "message"),
		"items": item_rules(data.get("items")),
	}
	if not isinstance(options["execution_states"], dict):
		raise MappingError("execution_states must map MTConnect execution values to FoaMES states")
	# Build one mapper now so a bad state name or warnings value fails at load, not at the first event.
	from foames_mtconnect.mapping import DeviceMapper

	DeviceMapper("check", **options)
	return Poller(
		client,
		machines=machines,
		mapper_options=options,
		checkpoint=_checkpoint(checkpoint),
		count=_number(data, "count", int, 1000),
	)


def load(path: str, *, checkpoint: str | None = None, opener=None) -> Poller:
	with open(
		path, encoding="utf-8"
	) as f:  # nosemgrep  # NOSONAR  # skipcq: PTC-W6004 -- the operator names the config file
		try:
			data = json.load(f)
		except ValueError as e:
			raise MappingError(f"{path} is not valid JSON: {e}") from e
	return from_dict(data, checkpoint=checkpoint, opener=opener)
