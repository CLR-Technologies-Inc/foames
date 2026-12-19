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

"""Follow an agent's buffer with `current` and `sample`, keeping the place in a checkpoint.

A fresh start reads `probe`, then `current`, and sends that snapshot (the machines' state now,
their part counts and any active faults). It then reads `sample` from the snapshot's
`nextSequence` onwards. Before each post the checkpoint file records, in one atomic write, the
agent's instance id, the next sequence after the batch, the part-count totals and the batch itself
as the pending outbox. Once FoaMES has answered, the outbox is cleared. A restart that finds a
pending outbox posts it again before reading anything new; event ids are deterministic, so FoaMES
stores what it missed and rejects what it already holds as duplicates.

A restart with a checkpoint from the same agent instance primes the mappers with `current?at=`
the last sequence posted, sends nothing for it, and carries on with `sample` from the checkpoint,
so a bridge that was down for a while catches up on the agent's buffer without a gap. When the
buffer has moved past the checkpoint (OUT_OF_RANGE), or the agent restarted with a new instance id
(its sequence numbers start again), the gap is logged and the bridge starts fresh from `current`.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import dataclass, field

from foames_mtconnect.agent import AgentClient, AgentError, Device
from foames_mtconnect.mapping import DeviceMapper

log = logging.getLogger("foames_mtconnect")


def _numbers(values: dict) -> dict[str, float]:
	return {str(k): float(v) for k, v in values.items()}


def _parse_counts(counts: dict) -> dict[str, dict]:
	"""Each machine's {"totals": {counter: n}, "items": {counter: {item: n}}}, as numbers."""
	parsed = {}
	for machine, state in counts.items():
		items = {str(c): _numbers(v) for c, v in state.get("items", {}).items()}
		parsed[str(machine)] = {"totals": _numbers(state.get("totals", {})), "items": items}
	return parsed


class Checkpoint:
	"""{"instance_id", "next_sequence", "counts", "pending"} in a JSON file, written atomically;
	None keeps it in memory. "counts" holds each machine's counter totals and per-item values, so a
	restart or a fresh start after a gap carries the totals on instead of starting them again.
	"pending" is the outbox: the events of a post FoaMES has not yet confirmed."""

	def __init__(self, path: str | None):
		self.path = path
		self.instance_id: str | None = None
		self.next_sequence: int | None = None
		self.counts: dict[str, dict] = {}
		self.pending: list[dict] = []
		if path and os.path.exists(path):
			try:
				with open(path, encoding="utf-8") as f:  # nosemgrep
					data = json.load(f)
				self.instance_id = str(data.get("instance_id") or "") or None
				sequence = data.get("next_sequence")
				self.next_sequence = int(sequence) if sequence is not None else None
				self.counts = _parse_counts(data.get("counts") or {})
				pending = data.get("pending") or []
				if not isinstance(pending, list) or not all(isinstance(e, dict) for e in pending):
					raise TypeError("pending must be a list of events")
				self.pending = pending
			except (AttributeError, TypeError, ValueError) as e:
				raise ValueError(f"checkpoint {path} is not valid: {e}") from e

	def save(
		self,
		instance_id: str,
		next_sequence: int,
		counts: dict[str, dict] | None = None,
		pending: list[dict] | None = None,
	) -> None:
		self.instance_id, self.next_sequence = instance_id, next_sequence
		if counts is not None:
			self.counts = counts
		self.pending = list(pending or [])
		self._write()

	def clear_pending(self) -> None:
		"""FoaMES has answered for the outbox: nothing is waiting any more."""
		if self.pending:
			self.pending = []
			self._write()

	def _write(self) -> None:
		if not self.path:
			return
		folder = os.path.dirname(os.path.abspath(self.path))
		os.makedirs(folder, exist_ok=True)
		fd, tmp = tempfile.mkstemp(dir=folder, prefix=".mtconnect-checkpoint-")
		with os.fdopen(fd, "w", encoding="utf-8") as f:
			json.dump(
				{
					"instance_id": self.instance_id,
					"next_sequence": self.next_sequence,
					"counts": self.counts,
					"pending": self.pending,
				},
				f,
				default=str,
			)
			f.flush()
			os.fsync(f.fileno())
		os.replace(tmp, self.path)


@dataclass
class PassResult:
	events: list[dict] = field(default_factory=list)
	fresh: bool = False
	gap: str = ""
	more: bool = False  # the agent holds more after this pass


class Poller:
	def __init__(
		self,
		client: AgentClient,
		*,
		machines: dict[str, str] | None = None,
		mapper_options: dict | None = None,
		checkpoint: Checkpoint | None = None,
		count: int = 1000,
	):
		self.client = client
		self.machines = machines or {}
		self.mapper_options = mapper_options or {}
		self.checkpoint = checkpoint or Checkpoint(None)
		self.count = max(int(count), 1)
		self.devices: dict[str, Device] = {}
		self.mappers: dict[str, DeviceMapper] = {}
		self.instance_id: str | None = None
		self.next_sequence: int | None = None
		self.skipped_devices: set[str] = set()

	def machine_for(self, device: Device) -> str | None:
		"""The FoaMES machine source id for a device: the mapping by uuid, then by name; with no
		mapping at all, the device name itself."""
		if not self.machines:
			return device.name or device.uuid or None
		return self.machines.get(device.uuid) or self.machines.get(device.name)

	def load_devices(self) -> None:
		"""Read the agent's probe and build a mapper for each device with a FoaMES machine."""
		header, devices = self.client.probe()
		counts = {**self.checkpoint.counts, **self.count_state()}
		self.devices, self.mappers = {}, {}
		for device in devices:
			self.devices[device.name] = device
			machine = self.machine_for(device)
			if not machine:
				if device.name not in self.skipped_devices:
					log.info("device %s has no FoaMES machine in the configuration; skipped", device.name)
				self.skipped_devices.add(device.name)
				continue
			mapper = DeviceMapper(machine, device, instance=header.instance_id, **self.mapper_options)
			if isinstance(counts.get(machine), dict):
				mapper.restore_counts(counts[machine])
			self.mappers[device.name] = mapper
		if self.machines:
			known = {d.name for d in devices} | {d.uuid for d in devices}
			for key in sorted(set(self.machines) - known):
				log.warning("configured device %s is not on the agent", key)

	def count_state(self) -> dict[str, dict]:
		return {m.machine: m.count_state() for m in self.mappers.values()}

	def _by_device(self, observations) -> dict[str, list]:
		grouped: dict[str, list] = {}
		for obs in observations:
			if obs.device in self.mappers:
				grouped.setdefault(obs.device, []).append(obs)
		return grouped

	def start(self) -> PassResult:
		"""Fresh start, or resume from the checkpoint when it is still in the agent's buffer."""
		self.load_devices()
		if self.checkpoint.instance_id and self.checkpoint.next_sequence is not None:
			try:
				header, observations = self.client.current(self.devices, at=self.checkpoint.next_sequence - 1)
			except AgentError as e:
				if e.code not in ("OUT_OF_RANGE", "INVALID_REQUEST"):
					raise  # the agent is unreachable: keep the checkpoint and try again later
				return self._fresh(f"cannot resume from the checkpoint ({e})")
			if header.instance_id != self.checkpoint.instance_id:
				return self._fresh("the agent restarted since the checkpoint (new instance id)")
			self.instance_id = header.instance_id
			for device, group in self._by_device(observations).items():
				self.mappers[device].snapshot(group, emit=False)
			self.next_sequence = self.checkpoint.next_sequence
			return PassResult()
		return self._fresh("")

	def read_current(self) -> PassResult:
		"""Probe the agent and turn its current values into events, as a fresh start does."""
		self.load_devices()
		return self._fresh("")

	def _fresh(self, gap: str) -> PassResult:
		if gap:
			log.warning("%s; starting again from the agent's current values", gap)
			self.load_devices()
		header, observations = self.client.current(self.devices)
		self.instance_id = header.instance_id
		for mapper in self.mappers.values():
			mapper.instance = header.instance_id
		events: list[dict] = []
		for device, group in self._by_device(observations).items():
			events += self.mappers[device].snapshot(
				group, marker=header.next_sequence, at=header.creation_time
			)
		self.next_sequence = header.next_sequence
		return PassResult(events=events, fresh=True, gap=gap)

	def poll(self) -> PassResult:
		"""One `sample` read from the next sequence. Call `start` first."""
		if self.next_sequence is None:
			return self.start()
		try:
			header, observations = self.client.sample(
				self.devices, start=self.next_sequence, count=self.count
			)
		except AgentError as e:
			if e.code in ("OUT_OF_RANGE", "INVALID_REQUEST"):
				return self._fresh(f"sequence {self.next_sequence} is no longer in the agent's buffer")
			raise
		if header.instance_id != self.instance_id:
			return self._fresh("the agent restarted (new instance id)")
		if header.first_sequence is not None and self.next_sequence < header.first_sequence:
			lost = header.first_sequence - self.next_sequence
			return self._fresh(f"{lost} observations left the agent's buffer before they were read")
		events: list[dict] = []
		for obs in observations:
			mapper = self.mappers.get(obs.device)
			if mapper:
				events += mapper.observe(obs)
		if header.next_sequence is not None:
			self.next_sequence = header.next_sequence
		more = (
			header.last_sequence is not None
			and header.next_sequence is not None
			and header.next_sequence <= header.last_sequence
		)
		return PassResult(events=events, more=more)

	def stage(self, events: list[dict]) -> None:
		"""Record the place and the counter totals a batch reaches, and the batch itself as the
		pending outbox, before posting it. All three are written together, so a restart resumes
		after the batch with totals that match it and posts the outbox again first: a batch that
		FoaMES took is rejected as duplicates, and a batch that never arrived is delivered. Nothing
		is lost and nothing is counted twice."""
		if self.instance_id and self.next_sequence is not None:
			self.checkpoint.save(self.instance_id, self.next_sequence, self.count_state(), events)

	def commit(self) -> None:
		"""Record the place reached, after FoaMES has taken the events up to it; clears the outbox."""
		if self.instance_id and self.next_sequence is not None:
			self.checkpoint.save(self.instance_id, self.next_sequence, self.count_state())
