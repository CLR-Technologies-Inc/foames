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

"""The backend protocol, documented for C and Rust adapters to mirror."""

from __future__ import annotations


class Backend:
	"""Base class. Subclasses set `name` and implement load/infer."""

	name = "base"

	@staticmethod
	def load(model_path: str, manifest: dict) -> None:
		raise NotImplementedError

	@staticmethod
	def infer(inputs: list):
		raise NotImplementedError

	@staticmethod
	def peak_memory_bytes() -> int | None:
		"""Backend-private peak memory if measurable; the harness uses process RSS."""
		return None

	@staticmethod
	def artifact_size_bytes() -> int | None:
		"""Deployed artifact size (binary for compiled backends); None if not meaningful."""
		return None

	@staticmethod
	def versions() -> dict:
		return {}

	@staticmethod
	def runtime() -> str | None:
		return None


def flatten(vector) -> list[float]:
	"""Nested lists -> flat list of floats, for MLP-style backends."""
	out = []

	def walk(v):
		if isinstance(v, list):
			for x in v:
				walk(x)
		else:
			out.append(float(v))

	walk(vector)
	return out
