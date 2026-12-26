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

"""The mock adapter: the suite's own test double, never a model.

Modes (``--adapter mock:<mode>``):

- ``oracle``: answers from the reference, through the scorer's ``oracle()``. A correct scorer
  gives the oracle its best score, which is what ``validate`` checks.
- ``baseline``: answers with the task's trivial baseline.
- ``malformed``: answers with output that breaks the output schema.
- ``refuse``: refuses every item.
- ``error``: reports an error for every item.
- ``surrogate-asr``: transcribes surrogate-voice audio (the default speech judge in tests).

Results from the mock adapter are always marked unpublishable.
"""

from __future__ import annotations

from pathlib import Path

from foames_ai_tasks import __version__
from foames_ai_tasks.adapters import Adapter

MODES = ("oracle", "baseline", "malformed", "refuse", "error", "surrogate-asr")


class MockAdapter(Adapter):
	name = "mock"

	def __init__(self, mode: str = "oracle"):
		if mode not in MODES:
			raise ValueError(f"mock mode must be one of {MODES}")
		self.mode = mode
		self.task = None
		self.root = None
		self.items: dict = {}
		self._baseline = None

	def bind(self, task, root: Path, split: str) -> None:
		from foames_ai_tasks import dataset as D

		self.task = task
		self.root = root
		self.items = {i.id: i for s in ("dev", "test") for i in D.load_items(root, s)}
		self.dev = [i for i in self.items.values() if i.split == "dev"]

	def hello(self, request: dict) -> dict:
		return {
			"name": f"mock-{self.mode}",
			"revision": f"suite-{__version__}",
			"adapter_version": __version__,
		}

	def _ctx(self, run_dir: Path):
		from foames_ai_tasks.scoring import Ctx

		return Ctx(task=self.task, root=self.root, run_dir=run_dir, dev_items=self.dev)

	def predict(self, request: dict) -> dict:
		if self.mode == "surrogate-asr":
			from foames_ai_tasks import media, voice

			samples, rate = media.read_wav(request["input"]["audio"])
			return {"output": {"text": voice.decode_surrogate(samples, rate)}}
		if self.mode == "refuse":
			return {"refused": True, "reason": "mock refusal"}
		if self.mode == "error":
			return {"error": "mock error"}
		if self.mode == "malformed":
			return {"output": {"__malformed__": [1, 2, 3]}}
		out_dir = Path(request["output_dir"])
		item = self.items[request["item_id"]]
		ctx = self._ctx(out_dir.parent.parent)
		if self.mode == "baseline":
			if self._baseline is None:
				self._baseline = self.task.baseline.make(ctx.dev_items, ctx)
			from foames_ai_tasks.task import Item

			return {
				"output": self._baseline(
					Item(item.id, item.split, item.group, request["input"], None, {}), out_dir
				)
			}
		return {"output": self.task.scorer.oracle(item, out_dir, ctx)}

	def act(self, request: dict) -> dict:
		if self.mode == "refuse":
			return {"refused": True, "reason": "mock refusal"}
		if self.mode == "error":
			return {"error": "mock error"}
		if self.mode == "malformed":
			return {"action": {"__malformed__": True}}
		item = self.items[request["item_id"]]
		if self.mode == "baseline":
			if self._baseline is None:
				ctx = self._ctx(Path("."))
				self._baseline = self.task.baseline.make(ctx.dev_items, ctx)
			return {"action": self._baseline(item, request["observation"])}
		return {"action": self.task.scorer.oracle_policy(item, request["observation"])}
