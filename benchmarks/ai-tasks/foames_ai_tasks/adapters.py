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

"""The one adapter interface every model is evaluated through.

An adapter is supplied by whoever runs the benchmark. The suite talks to it in one of two ways:

- ``cmd:<command line>``: a separate process, in any language, that reads one JSON request per
  line on stdin and writes one JSON response per line on stdout (docs/adapter-protocol.md).
- ``py:<module or file.py>:<Class>``: a Python class with the same methods, loaded in process.

Requests and responses:

    {"type": "hello", "protocol": 1, "suite": "<version>"}
        -> {"name": ..., "revision": ..., "adapter_version": ..., "hardware": {...}?}
    {"type": "predict", "task": id, "task_version": v, "item_id": ..., "input": {...},
     "input_schema": {...}, "output_schema": {...}, "output_dir": "<absolute path>"}
        -> {"output": {...}, "cost_usd": 0.001?, "refused": false?}
        or {"refused": true, "reason": "..."} or {"error": "..."}
    {"type": "act", "task": id, "item_id": ..., "episode_step": n, "observation": {...},
     "action_schema": {...}} -> {"action": {...}}
    {"type": "close"} -> {"peak_memory_mb": ...?, "cost_usd": ...?}

Paths in inputs are absolute and read-only. Files an adapter generates go under ``output_dir``
and are named in the output by path (absolute, or relative to ``output_dir``).
"""

from __future__ import annotations

import importlib
import importlib.util
import inspect
import json
import os
import shlex
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

PROTOCOL = 1


def split_command(command: str) -> list[str]:
	"""Split a command line into arguments. On POSIX this is shell-style splitting. On Windows it
	follows the rules programs use to read their own command line: whitespace separates
	arguments outside double quotes, a quote anywhere in an argument starts or ends a quoted
	part (so ``--model="C:\\My Models\\m"`` stays one argument), and backslashes are literal
	except directly before a quote."""
	if os.name != "nt":
		return shlex.split(command)
	return _split_windows(command)


def _split_windows(command: str) -> list[str]:
	args: list[str] = []
	cur: list[str] = []
	in_arg = quoted = False
	i, n = 0, len(command)
	while i < n:
		c = command[i]
		if c == "\\":
			j = i
			while j < n and command[j] == "\\":
				j += 1
			count = j - i
			if j < n and command[j] == '"':
				cur.append("\\" * (count // 2))
				if count % 2:
					cur.append('"')
					j += 1
			else:
				cur.append("\\" * count)
			in_arg = True
			i = j
			continue
		if c == '"':
			if quoted and i + 1 < n and command[i + 1] == '"':
				cur.append('"')  # "" inside quotes is a literal quote
				i += 2
				continue
			quoted = not quoted
			in_arg = True
		elif c in " \t" and not quoted:
			if in_arg:
				args.append("".join(cur))
				cur, in_arg = [], False
		else:
			cur.append(c)
			in_arg = True
		i += 1
	if in_arg:
		args.append("".join(cur))
	return args


class AdapterError(RuntimeError):
	"""The adapter process failed or answered with something that is not JSON."""


class Adapter:
	"""Base class and the in-process interface."""

	name = "adapter"

	def hello(self, request: dict) -> dict:  # pragma: no cover - interface
		raise NotImplementedError

	def predict(self, request: dict) -> dict:  # pragma: no cover - interface
		raise NotImplementedError

	def act(self, request: dict) -> dict:  # pragma: no cover - interface
		raise NotImplementedError

	def close(self, request: dict | None = None) -> dict:
		return {}


def close_adapter(adapter: Any) -> dict:
	"""Send ``close`` and return its answer. An in-process adapter may define ``close`` with or
	without the request argument, or not at all; a failure here never loses the run."""
	close = getattr(adapter, "close", None)
	if close is None:
		return {}
	request = {"type": "close"}
	try:
		takes_request = bool(inspect.signature(close).parameters)
	except (TypeError, ValueError):
		takes_request = True
	try:
		answer = close(request) if takes_request else close()
	except Exception as exc:  # the predictions are already recorded
		print(f"warning: adapter close failed: {type(exc).__name__}: {exc}", file=sys.stderr)
		return {}
	return answer if isinstance(answer, dict) else {}


class SubprocessAdapter(Adapter):
	"""JSON lines over the stdio of a child process."""

	def __init__(self, command: str, timeout_s: float = 600.0, env: dict | None = None):
		self.command = command
		self.timeout_s = timeout_s
		argv = split_command(command)
		try:
			self.proc = subprocess.Popen(
				argv,
				stdin=subprocess.PIPE,
				stdout=subprocess.PIPE,
				stderr=None,
				text=True,
				encoding="utf-8",
				bufsize=1,
				env={**os.environ, **(env or {})},
			)
		except OSError as exc:
			raise AdapterError(f"cannot start adapter {command!r}: {exc}") from exc
		self.name = argv[0]

	def _call(self, request: dict) -> dict:
		if self.proc.poll() is not None:
			raise AdapterError(f"adapter exited with code {self.proc.returncode}")
		if self.proc.stdin is None or self.proc.stdout is None:
			raise AdapterError("adapter has no stdio pipes")
		self.proc.stdin.write(json.dumps(request) + "\n")
		self.proc.stdin.flush()
		result: dict[str, Any] = {}

		def read():
			result["line"] = self.proc.stdout.readline()

		reader = threading.Thread(target=read, daemon=True)
		reader.start()
		reader.join(self.timeout_s)
		if reader.is_alive():
			self.proc.kill()
			raise AdapterError(f"adapter did not answer within {self.timeout_s:.0f} s")
		line = result.get("line", "")
		if not line:
			raise AdapterError("adapter closed its output")
		try:
			answer = json.loads(line)
		except json.JSONDecodeError as exc:
			raise AdapterError(f"adapter wrote a line that is not JSON: {line[:200]!r}") from exc
		if not isinstance(answer, dict):
			raise AdapterError("adapter answer is not a JSON object")
		return answer

	def hello(self, request: dict) -> dict:
		return self._call(request)

	def predict(self, request: dict) -> dict:
		return self._call(request)

	def act(self, request: dict) -> dict:
		return self._call(request)

	def close(self, request: dict | None = None) -> dict:
		answer: dict = {}
		try:
			if self.proc.poll() is None:
				answer = self._call(request or {"type": "close"})
		except AdapterError:
			answer = {}
		finally:
			try:
				if self.proc.stdin:
					self.proc.stdin.close()
				self.proc.wait(timeout=30)
			except (OSError, subprocess.TimeoutExpired):
				self.proc.kill()
				self.proc.wait()
			if self.proc.stdout:
				self.proc.stdout.close()
		return answer


def _load_class(spec: str):
	target, _, cls_name = spec.rpartition(":")
	if not target or not cls_name:
		raise AdapterError("a Python adapter is py:<module or path.py>:<Class>")
	if target.endswith(".py"):
		path = Path(target).resolve()
		mod_spec = importlib.util.spec_from_file_location(f"_fat_adapter_{path.stem}", path)
		if mod_spec is None or mod_spec.loader is None:
			raise AdapterError(f"cannot load {path}")
		module = importlib.util.module_from_spec(mod_spec)
		sys.modules[mod_spec.name] = module
		mod_spec.loader.exec_module(module)
	else:
		module = importlib.import_module(target)
	try:
		return getattr(module, cls_name)
	except AttributeError as exc:
		raise AdapterError(f"{target} has no class {cls_name}") from exc


def open_adapter(spec: str, options: dict | None = None, timeout_s: float = 600.0) -> Adapter:
	"""``cmd:...``, ``py:...`` or ``mock[:mode]``."""
	options = options or {}
	if spec.startswith("cmd:"):
		return SubprocessAdapter(spec[4:], timeout_s=timeout_s)
	if spec.startswith("py:"):
		cls = _load_class(spec[3:])
		return cls(**options)
	if spec == "mock" or spec.startswith("mock:"):
		from foames_ai_tasks.mock import MockAdapter

		mode = spec.partition(":")[2] or "oracle"
		return MockAdapter(mode=mode, **options)
	raise AdapterError(f"unknown adapter spec {spec!r}: use cmd:..., py:... or mock[:mode]")


def is_mock(spec: str) -> bool:
	return spec == "mock" or spec.startswith("mock:")
