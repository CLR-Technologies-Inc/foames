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

"""Bridge configuration: where the FreeCAD runtime is and what it may touch.

Configuration is a JSON file; secrets never belong in it (this bridge needs
none). `allowed_roots` confines inspection to operator-chosen directories;
`max_bytes` and `timeout_seconds` bound each run. This module imports nothing
outside the standard library.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

DEFAULT_MAX_BYTES = 200 * 1024 * 1024  # 200 MiB
DEFAULT_TIMEOUT = 120.0
PROBE_NAME = "freecad_probe.py"


class ConfigError(Exception):
	pass


@dataclass
class Config:
	#: Path to FreeCAD's Python (or `freecadcmd`/`FreeCADCmd`); empty means "probe PATH".
	freecad_python: str = ""
	#: Directories inspection may read from; empty means the current directory only.
	allowed_roots: list = field(default_factory=list)
	max_bytes: int = DEFAULT_MAX_BYTES
	timeout_seconds: float = DEFAULT_TIMEOUT
	#: Optional: explicit path to freecad_probe.py (default: beside this package).
	probe_script: str = ""

	@classmethod
	def from_dict(cls, data: dict) -> Config:
		if not isinstance(data, dict):
			raise ConfigError("configuration must be a JSON object")
		roots = data.get("allowed_roots") or []
		if not isinstance(roots, list) or not all(isinstance(r, str) for r in roots):
			raise ConfigError("allowed_roots must be a list of directory paths")
		raw_bytes = data.get("max_bytes")
		max_bytes = int(DEFAULT_MAX_BYTES if raw_bytes is None else raw_bytes)
		if max_bytes <= 0:
			raise ConfigError("max_bytes must be positive")
		raw_timeout = data.get("timeout_seconds")
		timeout = float(DEFAULT_TIMEOUT if raw_timeout is None else raw_timeout)
		if timeout <= 0:
			raise ConfigError("timeout_seconds must be positive")
		return cls(
			freecad_python=str(data.get("freecad_python") or ""),
			allowed_roots=[os.path.abspath(os.path.expanduser(r)) for r in roots],
			max_bytes=max_bytes,
			timeout_seconds=timeout,
			probe_script=str(data.get("probe_script") or ""),
		)

	@classmethod
	def load(cls, path: str) -> Config:
		try:
			with open(
				path, encoding="utf-8"
			) as f:  # nosemgrep  # NOSONAR  # skipcq: PTC-W6004 -- the operator names the config file
				data = json.load(f)
		except OSError as e:
			raise ConfigError(f"cannot read configuration {path}: {e}") from e
		except ValueError as e:
			raise ConfigError(f"configuration {path} is not valid JSON: {e}") from e
		return cls.from_dict(data)

	@staticmethod
	def default_probe_script() -> str:
		import foames_freecad

		return os.path.join(os.path.dirname(os.path.abspath(foames_freecad.__file__)), PROBE_NAME)

	def probe(self) -> str:
		return self.probe_script or self.default_probe_script()
