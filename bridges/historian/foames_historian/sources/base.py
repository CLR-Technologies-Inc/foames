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

"""The read-only contract every historian source keeps."""

from __future__ import annotations

from datetime import datetime, timedelta

from foames_historian.model import AGGREGATES, Sample, aggregate


class Source:
	"""A historian, read-only.

	read(tag, start, end)                         raw samples with start <= t < end, oldest first
	read(tag, start, end, interval=, aggregate=)  one sample per whole bucket, stamped at its start

	Subclasses implement `_read_raw` and, when the historian aggregates on the server,
	`_read_aggregated`; otherwise raw samples are bucketed here (see `model.aggregate`).
	`name` identifies the source in event ids and provenance, so keep it stable once events have
	been sent."""

	kind = "source"

	def __init__(self, name: str):
		self.name = name or self.kind

	def read(
		self,
		tag: str,
		start: datetime,
		end: datetime,
		*,
		interval: timedelta | None = None,
		aggregate: str
		| None = None,  # skipcq: PYL-W0621 — public kwarg callers pass aggregate=; shadows the imported aggregate()
	) -> list[Sample]:
		if end <= start:
			return []
		if interval is None:
			samples = self._read_raw(tag, start, end)
			return sorted((s for s in samples if start <= s.timestamp < end), key=lambda s: s.timestamp)
		how = aggregate or "mean"
		if how not in AGGREGATES:
			raise ValueError(f"unknown aggregate {how!r}; use {', '.join(AGGREGATES)}")
		samples = self._read_aggregated(tag, start, end, interval, how)
		return sorted((s for s in samples if start <= s.timestamp < end), key=lambda s: s.timestamp)

	@staticmethod
	def _read_raw(tag, start, end) -> list[Sample]:
		raise NotImplementedError

	def _read_aggregated(self, tag, start, end, interval, how) -> list[Sample]:
		return aggregate(self._read_raw(tag, start, end), start, end, interval, how)

	@staticmethod
	def close():
		pass  # sources without a session have nothing to close

	def __enter__(self):
		return self

	def __exit__(self, *exc):
		self.close()
