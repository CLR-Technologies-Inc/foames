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

"""Case execution: run an allowlisted OpenFOAM pipeline in a confined directory.

The runner copies the case's tutorial directory into a per-run work directory,
applies only the manifest's declared numeric params to `system/controlDict`,
then runs the fixed command pipeline (`blockMesh`, `checkMesh`, the case's
solver, its extra steps and `postProcess`) with per-command timeouts. There is
no shell, no caller-supplied command and no path outside the work directory.
OpenFOAM binaries are expected on the worker's PATH (container or host install);
this module imports nothing outside the standard library.
"""

from __future__ import annotations

import os
import re
import signal
import shutil
import subprocess
import time

from foames_openfoam.cases import CaseSpec

CONTROL_DICT = os.path.join("system", "controlDict")
_PARAM_FIELDS = {"end_time": "endTime", "write_interval": "writeInterval"}
_SOLVING = re.compile(r"Solving for (\w+)")
_FINAL_RESIDUAL = re.compile(r"Final residual =\s*([0-9.eE+-]+)")


class RunnerError(Exception):
	pass


class Cancelled(Exception):
	pass


def _cancel_flag(work_dir: str) -> str:
	return os.path.join(work_dir, "CANCEL")


def request_cancel(work_dir: str) -> None:
	"""Ask a running job to stop during the current command or at the next boundary."""
	os.makedirs(work_dir, exist_ok=True)
	with open(  # nosemgrep  # skipcq: PTC-W6004 -- work_dir is derived from the validated run id
		_cancel_flag(work_dir), "w"
	) as f:
		f.write("cancel")


def _check_cancel(work_dir: str) -> None:
	if os.path.exists(_cancel_flag(work_dir)):
		raise Cancelled()


def _work_size(work_dir: str) -> int:
	"""Return bytes stored beneath a run directory without following symlinks."""
	total = 0
	for root, directories, files in os.walk(work_dir, followlinks=False):
		directories[:] = [name for name in directories if not os.path.islink(os.path.join(root, name))]
		for name in files:
			try:
				total += os.stat(os.path.join(root, name), follow_symlinks=False).st_size
			except OSError:
				continue
	return total


def _stop_process(proc: subprocess.Popen) -> None:
	"""Stop the solver and any child processes started in its process group."""
	try:
		if os.name == "posix":
			os.killpg(proc.pid, signal.SIGTERM)
		else:
			proc.terminate()
	except ProcessLookupError:
		return
	try:
		proc.wait(timeout=5)
	except subprocess.TimeoutExpired:
		if os.name == "posix":
			os.killpg(proc.pid, signal.SIGKILL)
		else:
			proc.kill()
		proc.wait()


def _apply_params(case_dir: str, spec: CaseSpec, params: dict) -> list:
	"""Write declared numeric params into the copied controlDict; returns what changed."""
	applied = []  # skipcq: TYP-068
	control = os.path.join(case_dir, CONTROL_DICT)
	if not params or not os.path.isfile(control):
		return applied
	with open(control, encoding="utf-8", errors="replace") as f:  # nosemgrep
		text = f.read()
	for key, value in params.items():
		field = _PARAM_FIELDS.get(key)
		if field is None or field not in spec.params:
			continue
		pattern = re.compile(r"(\b" + re.escape(field) + r"\s+)[0-9.eE+-]+")
		new_text, count = pattern.subn(rf"\g<1>{float(value):g}", text, count=1)
		if count:
			text = new_text
			applied.append(f"{field}={float(value):g}")
	with open(control, "w", encoding="utf-8") as f:  # nosemgrep
		f.write(text)
	return applied


def _run_command(
	cmd: list,
	cwd: str,
	log_path: str,
	timeout: float,
	work_dir: str,
	max_work_bytes: int | None = None,
) -> tuple:
	"""One allowlisted command; logs to file; returns (returncode, seconds)."""
	_check_cancel(work_dir)
	cmd = [shutil.which(cmd[0]) or cmd[0], *cmd[1:]]
	start = time.monotonic()
	with open(  # nosemgrep  # NOSONAR  # skipcq: PTC-W6004 -- log_path is derived inside the per-run work dir
		log_path, "w", encoding="utf-8", errors="replace"
	) as log:
		try:
			proc = subprocess.Popen(
				cmd,
				cwd=cwd,
				stdout=log,
				stderr=subprocess.STDOUT,
				start_new_session=os.name == "posix",
			)
		except FileNotFoundError as e:
			raise RunnerError(f"solver command not found: {cmd[0]}") from e
		while proc.poll() is None:
			elapsed = time.monotonic() - start
			if elapsed >= timeout:
				_stop_process(proc)
				return "timeout", elapsed
			if os.path.exists(_cancel_flag(work_dir)):
				_stop_process(proc)
				raise Cancelled()
			if max_work_bytes is not None and _work_size(work_dir) > max_work_bytes:
				_stop_process(proc)
				return "storage_limit", elapsed
			try:
				proc.wait(timeout=min(0.5, timeout - elapsed))
			except subprocess.TimeoutExpired:
				pass
	if max_work_bytes is not None and _work_size(work_dir) > max_work_bytes:
		return "storage_limit", time.monotonic() - start
	return proc.returncode, time.monotonic() - start


def residual_summary(log_text: str) -> dict:
	"""Last 'Final residual' per solved field, from a solver log. Pure.

	OpenFOAM prints `Solving for <field>, Initial residual = .., Final residual = ..`
	on one line; the last occurrence per field wins.
	"""
	out = {}
	for line in log_text.splitlines():
		solving = _SOLVING.search(line)
		residual = _FINAL_RESIDUAL.search(line)
		if not solving or not residual:
			continue
		try:
			out[solving.group(1)] = float(residual.group(1))
		except ValueError:
			continue
	if not out:
		# Fallback: report the last final residual seen, field unnamed.
		matches = _FINAL_RESIDUAL.findall(log_text)
		if matches:
			try:
				out["last"] = float(matches[-1])
			except ValueError:
				pass
	return out


def run_case(
	spec: CaseSpec,
	params: dict,
	work_dir: str,
	*,
	tutorials_root: str,
	command_timeout: float = 3600.0,
	run_timeout: float = 14400.0,
	max_work_bytes: int | None = None,
) -> dict:
	"""Execute the case pipeline; returns result metadata. Raises RunnerError/Cancelled.

	`work_dir` is created fresh per run; `tutorials_root` is where the case's
	`tutorial` path resolves (the worker's $FOAM_TUTORIALS or a cases directory).
	"""
	case_src = os.path.join(tutorials_root, spec.tutorial)
	if not os.path.isdir(case_src):
		raise RunnerError(f"case files not found: {case_src}")
	os.makedirs(work_dir, exist_ok=True)
	case_dir = os.path.join(work_dir, "case")
	if os.path.exists(case_dir):
		shutil.rmtree(case_dir)
	shutil.copytree(case_src, case_dir, symlinks=False)
	applied = _apply_params(case_dir, spec, params)
	if max_work_bytes is not None and _work_size(work_dir) > max_work_bytes:
		return {"status": "failed", "reason": "run exceeded the storage budget", "logs": [], "artifacts": []}

	steps = ["blockMesh", "checkMesh", spec.solver, *spec.pipeline]
	logs, artifacts = [], []  # skipcq: TYP-068
	deadline = time.monotonic() + run_timeout
	mesh_ok = None
	for index, step in enumerate(steps):
		_check_cancel(work_dir)
		remaining = deadline - time.monotonic()
		if remaining <= 0:
			return {"status": "timed_out", "step": step, "logs": logs, "artifacts": artifacts}
		log_name = f"{index:02d}-{step}.log"
		log_path = os.path.join(work_dir, log_name)
		code, seconds = _run_command(
			[step],
			case_dir,
			log_path,
			min(command_timeout, remaining),
			work_dir,
			max_work_bytes=max_work_bytes,
		)
		logs.append({"step": step, "returncode": code, "seconds": round(seconds, 3), "log": log_name})
		artifacts.append(log_name)
		if code == "timeout":
			return {"status": "timed_out", "step": step, "logs": logs, "artifacts": artifacts}
		if code == "storage_limit":
			return {
				"status": "failed",
				"step": step,
				"reason": "run exceeded the storage budget",
				"logs": logs,
				"artifacts": artifacts,
			}
		if index == 1:  # checkMesh
			mesh_ok = code == 0
			if not mesh_ok:
				return {
					"status": "failed",
					"step": step,
					"reason": "checkMesh failed",
					"logs": logs,
					"artifacts": artifacts,
				}
		if code != 0:
			return {
				"status": "failed",
				"step": step,
				"reason": f"{step} exited {code}",
				"logs": logs,
				"artifacts": artifacts,
			}

	# Collect result fields: residuals from the solver log and postProcess output listing.
	solver_log = os.path.join(work_dir, f"{steps.index(spec.solver):02d}-{spec.solver}.log")
	residuals = {}
	try:
		with open(solver_log, encoding="utf-8", errors="replace") as f:  # nosemgrep
			residuals = residual_summary(f.read())
	except OSError:
		pass
	fields = []
	latest = os.path.join(case_dir, "postProcessing")
	if os.path.isdir(latest):
		fields = sorted(os.listdir(latest))[:200]
	return {
		"status": "succeeded",
		"mesh_ok": bool(mesh_ok),
		"params_applied": applied,
		"residuals": residuals,
		"postprocessed": fields,
		"logs": logs,
		"artifacts": artifacts,
	}
