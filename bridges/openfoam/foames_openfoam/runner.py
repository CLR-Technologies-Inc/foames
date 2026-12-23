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

import atexit
import contextlib
import os
import re
import shutil
import signal
import stat
import subprocess
import tempfile
import threading
import time

from foames_openfoam.cases import CaseSpec

CONTROL_DICT = os.path.join("system", "controlDict")
_PARAM_FIELDS = {"end_time": "endTime", "write_interval": "writeInterval"}
_SOLVING = re.compile(r"Solving for (\w+)")
_FINAL_RESIDUAL = re.compile(r"Final residual =\s*([0-9.eE+-]+)")
# How often a running command checks for cancellation, and how long it gets to stop after SIGTERM
# (OpenFOAM solvers write their current time step on SIGTERM when configured to) before SIGKILL.
POLL_SECONDS = 0.25
STOP_GRACE_SECONDS = 10.0
# Commands currently running, so provider shutdown stops them: each runs in its own process group
# and so receives no terminal Ctrl+C or hangup.
_LIVE: set = set()
_LIVE_LOCK = threading.Lock()


class RunnerError(Exception):
	pass


class Cancelled(Exception):
	pass


# FILE_ATTRIBUTE_REPARSE_POINT: Windows symbolic links and directory junctions both carry it.
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def _is_link(path: str) -> bool:
	"""True for a symbolic link and, on Windows, for any reparse point such as a directory
	junction, which os.path.islink does not report."""
	try:
		info = os.lstat(path)  # NOSONAR
	except OSError:
		return False
	return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & _REPARSE_POINT)


def _confined_work_dir(work_dir: str) -> str:
	"""Return the canonical run directory, refusing one that is itself a link or junction."""
	absolute = os.path.abspath(work_dir)
	if _is_link(absolute):
		raise RunnerError(f"run directory may not be a symbolic link or junction: {absolute}")
	return os.path.realpath(absolute)


def _inside(work_dir: str, relative: str) -> str:
	"""Join a fixed relative path onto the canonical run directory and confirm it stays inside.
	The join is normalised lexically, so a link planted at the final name is left for the caller
	to refuse (it opens with O_NOFOLLOW or checks with lexists) instead of being followed here."""
	root = _confined_work_dir(work_dir)
	path = os.path.normpath(os.path.join(root, relative))
	if not path.startswith(root.rstrip(os.sep) + os.sep):
		raise RunnerError(f"{relative!r} is not inside the run directory")
	return path


# POSIX guarantees that O_CREAT | O_EXCL never follows a link, a dangling one included, and
# O_NOFOLLOW exists there. Windows follows a dangling link on create, so it writes under a random
# name and renames over the target once the handle is closed; a rename replaces a planted link.
_EXCLUSIVE_CREATE_REFUSES_LINKS = hasattr(os, "O_NOFOLLOW")
# How many times a write retries when an entry reappears at its name between unlink and create
_CREATE_ATTEMPTS = 5
_CREATE_FLAGS = (
	os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
)
# How long Windows waits for a process the command started to release the file before the rename
_PUBLISH_ATTEMPTS = 20
_PUBLISH_DELAY_SECONDS = 0.25


def _create_fresh(path: str):
	"""POSIX: unlink whatever holds the name (a link itself, never its target) and create the file
	with O_EXCL | O_NOFOLLOW, which refuses any entry that reappears there."""
	for _ in range(_CREATE_ATTEMPTS):
		with contextlib.suppress(FileNotFoundError):
			os.unlink(path)
		try:
			fd = os.open(path, _CREATE_FLAGS, 0o600)
		except FileExistsError:
			continue
		return os.fdopen(fd, "w", encoding="utf-8", errors="replace")
	raise RunnerError(f"{os.path.basename(path)!r} keeps reappearing in the run directory")


def _publish(temporary: str, path: str) -> None:
	"""Windows: rename the closed temporary file over `path`, waiting briefly for any process the
	command started that still holds an inherited handle to it."""
	for _ in range(_PUBLISH_ATTEMPTS):
		try:
			os.replace(temporary, path)
			return
		except PermissionError:
			time.sleep(_PUBLISH_DELAY_SECONDS)
	raise RunnerError(
		f"{os.path.basename(path)!r} is still held open by a process the command started; "
		f"its contents are in {os.path.basename(temporary)!r}"
	)


@contextlib.contextmanager
def _open_for_write(path: str):
	"""Write a fresh file at `path` as text, never through a link planted at that name. On POSIX the
	file is created in place, so a command log is readable at its name while the command runs; on
	Windows it is written under a random name and published when the handle closes."""
	if _EXCLUSIVE_CREATE_REFUSES_LINKS:
		with _create_fresh(path) as target:
			yield target
		return
	fd, temporary = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".write-", suffix=".tmp")
	try:
		target = os.fdopen(fd, "w", encoding="utf-8", errors="replace")
	except BaseException:
		os.close(fd)
		with contextlib.suppress(OSError):
			os.unlink(temporary)
		raise
	completed = False
	try:
		with target:
			yield target
		completed = True
	finally:
		if completed:
			_publish(temporary, path)
		else:
			# The body raised or the generator was closed early: publish what was written, keeping
			# the original error.
			with contextlib.suppress(OSError, RunnerError):
				_publish(temporary, path)


def _cancel_flag(work_dir: str) -> str:
	return _inside(work_dir, "CANCEL")


def request_cancel(work_dir: str) -> None:
	"""Ask a running job to stop. The running command and every process it started are stopped
	within POLL_SECONDS plus the grace period, and no further command starts."""
	os.makedirs(_confined_work_dir(work_dir), exist_ok=True)
	flag = _cancel_flag(work_dir)
	if os.path.lexists(flag):
		return  # already requested; never write through whatever is there
	with _open_for_write(flag) as target:
		target.write("cancel")


def _work_size(work_dir: str) -> int:
	"""Return bytes stored beneath a run directory without following symlinks."""
	total = 0
	pending = [_confined_work_dir(work_dir)]
	while pending:
		try:
			entries = list(os.scandir(pending.pop()))  # NOSONAR
		except OSError:
			continue
		for entry in entries:
			try:
				if entry.is_dir(follow_symlinks=False):
					pending.append(entry.path)
				elif entry.is_file(follow_symlinks=False):
					total += entry.stat(follow_symlinks=False).st_size
			except OSError:
				continue
	return total


def _apply_params(case_dir: str, spec: CaseSpec, params: dict) -> list:
	"""Write declared numeric params into the copied controlDict; returns what changed."""
	applied = []  # skipcq: TYP-068
	control = _inside(case_dir, CONTROL_DICT)
	if not params or not os.path.isfile(control):  # NOSONAR
		return applied
	with open(control, encoding="utf-8", errors="replace") as f:  # nosemgrep  # NOSONAR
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
	with _open_for_write(control) as target:
		target.write(text)
	return applied


def cancel_requested(work_dir: str) -> bool:
	"""Any entry named CANCEL counts, a dangling link included; it is never followed."""
	return os.path.lexists(_cancel_flag(work_dir))  # NOSONAR


def _group_options() -> dict:
	"""Start the command in its own process group, so stopping it also stops what it started
	(decomposePar, mpirun ranks, a solver started by a wrapper script)."""
	if os.name == "nt":
		return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
	return {"start_new_session": True}


def _signal_group(proc: subprocess.Popen, *, force: bool = False) -> None:
	"""Ask the command's process group to stop (SIGTERM, or Ctrl+Break on Windows); with `force`,
	kill it (SIGKILL to the group, or TerminateProcess on Windows)."""
	try:
		if os.name == "nt":
			if force:
				proc.kill()
			else:
				proc.send_signal(signal.CTRL_BREAK_EVENT)
		else:
			os.killpg(proc.pid, signal.SIGKILL if force else signal.SIGTERM)
	except OSError:
		pass  # already gone (ProcessLookupError) or not ours to signal (PermissionError)


def _stop(proc: subprocess.Popen, grace: float) -> None:
	"""SIGTERM to the whole group, then SIGKILL to the group if it is still running after `grace`."""
	_signal_group(proc)
	try:
		proc.wait(timeout=grace)
	except subprocess.TimeoutExpired:
		pass
	# The leader may have exited while children it started still run in the group.
	_signal_group(proc, force=True)
	proc.wait()


def stop_all(grace: float | None = None) -> None:
	"""Stop every running command and its process group. Runs at interpreter exit, and the
	provider calls it on shutdown, so solvers end with the process that started them."""
	grace = STOP_GRACE_SECONDS if grace is None else grace
	with _LIVE_LOCK:
		procs = list(_LIVE)
	for proc in procs:
		if proc.poll() is None:
			_signal_group(proc)
	deadline = time.monotonic() + grace
	for proc in procs:
		try:
			proc.wait(timeout=max(0.0, deadline - time.monotonic()))
		except subprocess.TimeoutExpired:
			pass
		_signal_group(proc, force=True)
		proc.wait()


atexit.register(stop_all)


def _run_command(
	cmd: list,
	cwd: str,
	log_path: str,
	timeout: float,
	work_dir: str,
	*,
	poll: float | None = None,
	grace: float | None = None,
	max_work_bytes: int | None = None,
) -> tuple:
	"""One allowlisted command; logs to file; returns (returncode, seconds). A cancellation request
	or the timeout stops the running command and its process group, and so does a run directory
	that grows past `max_work_bytes` (returned as "storage_limit"). Raises Cancelled."""
	poll = POLL_SECONDS if poll is None else poll
	grace = STOP_GRACE_SECONDS if grace is None else grace
	if cancel_requested(work_dir):
		raise Cancelled()
	cmd = [shutil.which(cmd[0]) or cmd[0], *cmd[1:]]
	start = time.monotonic()
	log_file = _inside(work_dir, os.path.basename(log_path))
	if os.path.dirname(log_file) != _confined_work_dir(work_dir) or os.path.realpath(
		os.path.dirname(os.path.abspath(log_path))
	) != os.path.dirname(log_file):
		raise RunnerError("command logs must be written directly inside the run directory")
	with _open_for_write(log_file) as log:
		try:
			proc = subprocess.Popen(cmd, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, **_group_options())
		except FileNotFoundError as e:
			raise RunnerError(f"solver command not found: {cmd[0]}") from e
		with _LIVE_LOCK:
			_LIVE.add(proc)
		try:
			while True:
				try:
					code = proc.wait(timeout=poll)
					break
				except subprocess.TimeoutExpired:
					pass
				if cancel_requested(work_dir):
					_stop(proc, grace)
					raise Cancelled()
				if time.monotonic() - start >= timeout:
					_stop(proc, grace)
					return "timeout", time.monotonic() - start
				if max_work_bytes is not None and _work_size(work_dir) > max_work_bytes:
					_stop(proc, grace)
					return "storage_limit", time.monotonic() - start
		except BaseException:
			if proc.poll() is None:
				_stop(proc, grace)
			raise
		finally:
			with _LIVE_LOCK:
				_LIVE.discard(proc)
	if max_work_bytes is not None and _work_size(work_dir) > max_work_bytes:
		return "storage_limit", time.monotonic() - start
	return code, time.monotonic() - start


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
	if not os.path.isdir(case_src):  # NOSONAR
		raise RunnerError(f"case files not found: {case_src}")
	os.makedirs(os.path.abspath(work_dir), exist_ok=True)  # NOSONAR
	work_dir = _confined_work_dir(work_dir)
	case_dir = os.path.join(work_dir, "case")
	if os.path.exists(case_dir):  # NOSONAR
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
		if cancel_requested(work_dir):
			raise Cancelled()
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
		with open(solver_log, encoding="utf-8", errors="replace") as f:  # nosemgrep  # NOSONAR
			residuals = residual_summary(f.read())
	except OSError:
		pass
	fields = []
	latest = os.path.join(case_dir, "postProcessing")
	if os.path.isdir(latest):  # NOSONAR
		fields = sorted(os.listdir(latest))[:200]  # NOSONAR
	return {
		"status": "succeeded",
		"mesh_ok": bool(mesh_ok),
		"params_applied": applied,
		"residuals": residuals,
		"postprocessed": fields,
		"logs": logs,
		"artifacts": artifacts,
	}
