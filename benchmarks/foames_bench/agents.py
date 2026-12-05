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

"""Agent configurations and how one is run against a workspace.

An agent is a command line run in the workspace with the task prompt, so any coding agent with a
non-interactive mode fits: Claude Code, Codex CLI, Gemini CLI, OpenCode, Aider, or your own
script. Two built-in agents need nothing installed: `reference` applies the task's reference
solution (it validates the task and the grader) and `noop` changes nothing (the floor every
real agent must beat).
"""

import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from foames_bench.paths import BENCH_ROOT
from foames_bench.sandbox import NoSandbox

DEFAULT_CONFIG = BENCH_ROOT / "agents.json"


@dataclass
class Agent:
	name: str
	kind: str = "command"  # command, reference or noop
	command: list[str] = field(default_factory=list)
	stdin: bool = False
	model: str = ""
	reasoning_effort: str = ""
	version_command: list[str] = field(default_factory=list)
	tier: str = ""  # oss, baseline or frontier
	harness: str = ""
	usage_parser: str = "none"
	prices: dict | None = None
	env: dict = field(default_factory=dict)
	timeout_factor: float = 3.0
	# Local models: set 0.0 so runs count as costing nothing in tokens (electricity is not tracked).
	fixed_cost_usd: float | None = None
	# Docker sandbox options: {"image": ..., "network": ..., "env": [names], "mounts": ["host:target[:rw]"]}.
	sandbox: dict | None = None
	notes: str = ""

	def available(self) -> tuple[bool, str]:
		if self.kind != "command":
			return True, "built in"
		exe = self.command[0] if self.command else ""
		if not exe:
			return False, "no command"
		path = shutil.which(exe)
		return (True, path) if path else (False, f"{exe} not on PATH")


@dataclass
class RunResult:
	exit_code: int | None
	seconds: float
	timed_out: bool
	stdout: str
	stderr: str
	runtime: dict = field(default_factory=dict)


def load(config: Path | None = None) -> dict[str, Agent]:
	data = json.loads(Path(config or DEFAULT_CONFIG).read_text(encoding="utf-8"))
	agents = {}
	for row in data["agents"]:
		row = {k: v for k, v in row.items() if not k.startswith("_")}
		agents[row["name"]] = Agent(**row)
	return agents


def _expand(arg: str, values: dict) -> str:
	for key, value in values.items():
		arg = arg.replace("{" + key + "}", value)
	return arg


def _probe_version(command: list[str], workspace: Path, box, env: dict, forward=()) -> dict:
	"""Probe inside the same sandbox as the agent; record failures before any model request."""
	metadata: dict = {"command": command, "version": None, "exit_code": None, "timed_out": False}
	try:
		argv, probe_env = box.wrap(command, workspace, env, forward=forward)
		result = subprocess.run(
			argv, cwd=workspace, capture_output=True, text=True, env=probe_env, timeout=30, check=False
		)
		metadata.update(exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr)
		if result.returncode == 0:
			metadata["version"] = (result.stdout or result.stderr).strip() or None
	except subprocess.TimeoutExpired as e:
		metadata.update(timed_out=True, error=str(e))
	except OSError as e:
		metadata.update(exit_code=127, error=str(e))
	finally:
		box.cleanup()
	return metadata


def _record_result(run_dir: Path, result: RunResult) -> RunResult:
	(run_dir / "agent.stdout").write_text(result.stdout, encoding="utf-8")
	(run_dir / "agent.stderr").write_text(result.stderr, encoding="utf-8")
	(run_dir / "runtime.json").write_text(json.dumps(result.runtime, indent=1), encoding="utf-8")
	return result


def _run_builtin(agent: Agent, task, workspace: Path, start: float) -> RunResult | None:
	"""The no-op and reference agents run in process; any other kind returns None."""
	if agent.kind == "noop":
		return RunResult(0, 0.0, False, "", "")
	if agent.kind == "reference":
		reference = task.module("reference")
		if reference is None:
			raise SystemExit(f"task {task.id} has no reference.py")
		reference.apply(workspace)
		return RunResult(0, time.monotonic() - start, False, "", "")
	return None


def _execute(command: list, workspace: Path, prompt: str, stdin: bool, env: dict, timeout: float) -> tuple:
	"""Run the agent command; returns (exit code or None on timeout, timed out, stdout, stderr)."""
	try:
		proc = subprocess.run(
			command,
			cwd=workspace,
			input=prompt if stdin else None,
			stdin=None if stdin else subprocess.DEVNULL,
			capture_output=True,
			text=True,
			env=env,
			timeout=timeout,
			check=False,
		)
		return proc.returncode, False, proc.stdout, proc.stderr
	except subprocess.TimeoutExpired as e:
		out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
		err = e.stderr.decode() if isinstance(e.stderr, bytes) else (e.stderr or "")
		return None, True, out, err
	except FileNotFoundError as e:
		return 127, False, "", str(e)


def run(agent: Agent, task, workspace: Path, run_dir: Path, sandbox=None) -> RunResult:
	"""Run the agent once in the workspace, inside `sandbox` (see sandbox.py; None runs it
	directly). Output goes to run_dir/agent.stdout and .stderr."""
	box = sandbox or NoSandbox()
	prompt = task.prompt
	(run_dir / "prompt.md").write_text(prompt, encoding="utf-8")
	# The agent reads its prompt from inside the workspace: the run directory may be hidden from it.
	prompt_file = workspace / ".foames-bench" / "prompt.md"
	prompt_file.parent.mkdir(exist_ok=True)
	prompt_file.write_text(prompt, encoding="utf-8")
	start = time.monotonic()
	builtin = _run_builtin(agent, task, workspace, start)
	if builtin is not None:
		return builtin

	values = {
		"prompt": prompt,
		"prompt_file": box.inside(workspace, prompt_file),
		"workspace": box.inside(workspace, workspace),
		"model": agent.model,
		"reasoning_effort": agent.reasoning_effort,
	}
	command = [_expand(a, values) for a in agent.command]
	# Resolve on the host only: a container sees its own filesystem, not the host's PATH lookup.
	if command and box.name != "docker":
		command[0] = shutil.which(command[0]) or command[0]
	env = {**os.environ, **{k: _expand(str(v), values) for k, v in agent.env.items()}}
	runtime: dict = {
		"command": command,
		"requested_model": agent.model,
		"reasoning_effort": agent.reasoning_effort,
	}
	if agent.version_command:
		version_command = [_expand(a, values) for a in agent.version_command]
		probe = _probe_version(version_command, workspace, box, env, tuple(agent.env))
		runtime["version_probe"] = probe
		if not probe["version"]:
			failed = RunResult(
				probe["exit_code"] or 1,
				time.monotonic() - start,
				probe["timed_out"],
				"",
				"Agent version probe failed; see runtime.json",
				runtime,
			)
			return _record_result(run_dir, failed)
	command, env = box.wrap(command, workspace, env, forward=tuple(agent.env))
	timeout = task.budget_seconds * agent.timeout_factor
	try:
		code, timed_out, out, err = _execute(command, workspace, prompt, agent.stdin, env, timeout)
	finally:
		box.cleanup()
	seconds = time.monotonic() - start
	return _record_result(run_dir, RunResult(code, seconds, timed_out, out, err, runtime))
