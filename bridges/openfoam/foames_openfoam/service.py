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

"""The provider service: a small HTTP API that accepts case manifests and runs them.

Endpoints (all JSON; every route except health needs `Authorization: Bearer <token>`):

    GET  /health                      liveness + solver version probe
    GET  /cases                       registered case names and descriptions
    POST /runs                        {"manifest": {...}, "requester": "..."} -> run record (202)
    GET  /runs/{id}                   run status, timestamps, result summary
    POST /runs/{id}/cancel            stop the running solver and every later step
    GET  /runs/{id}/artifacts         artifact names (logs)
    GET  /runs/{id}/artifacts/{name}  one artifact's content (confined to the run dir)

Runs execute in a fixed-size worker pool; submission is idempotent via the
manifest's idempotency key. Standard library only.
"""

from __future__ import annotations

import hmac
import ipaddress
import json
import os
import queue
import shutil
import stat
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from foames_openfoam.cases import BUILTIN_CASES, get_case
from foames_openfoam.lifecycle import RUN_ID, Run, RunStore, idempotency_key, new_run_id
from foames_openfoam.manifest import ManifestError, config_hash, validate_manifest
from foames_openfoam.runner import (
	Cancelled,
	RunnerError,
	cancel_requested,
	request_cancel,
	run_case,
	stop_all,
)

API_VERSION = 1
MAX_BODY = 1024 * 1024
DEFAULT_MAX_ACTIVE_RUNS = 2
DEFAULT_MAX_QUEUED_RUNS = 8
DEFAULT_MAX_RUN_BYTES = 2 * 1024 * 1024 * 1024
DEFAULT_MAX_STORAGE_BYTES = 20 * 1024 * 1024 * 1024
DEFAULT_MAX_RETAINED_RUNS = 100
DEFAULT_RETENTION_SECONDS = 7 * 24 * 60 * 60
DEFAULT_MAX_REQUEST_THREADS = 16
DEFAULT_REQUEST_TIMEOUT = 30.0


class CapacityError(Exception):
	"""The provider cannot accept another run within its configured budgets."""


class CancelError(Exception):
	"""The provider could not record a cancellation request, so the run keeps going."""


class Provider:
	"""Run registry + executor. One instance per service process."""

	def __init__(
		self,
		work_root: str,
		tutorials_root: str,
		*,
		token: str = "",
		command_timeout: float = 3600.0,
		run_timeout: float = 14400.0,
		solver_version: str = "",
		max_active_runs: int = DEFAULT_MAX_ACTIVE_RUNS,
		max_queued_runs: int = DEFAULT_MAX_QUEUED_RUNS,
		max_run_bytes: int = DEFAULT_MAX_RUN_BYTES,
		max_storage_bytes: int = DEFAULT_MAX_STORAGE_BYTES,
		max_retained_runs: int = DEFAULT_MAX_RETAINED_RUNS,
		retention_seconds: float = DEFAULT_RETENTION_SECONDS,
	):
		if max_active_runs < 1 or max_queued_runs < 0:
			raise ValueError("max_active_runs must be positive and max_queued_runs cannot be negative")
		if max_run_bytes < 1 or max_storage_bytes < max_run_bytes:
			raise ValueError("max_storage_bytes must be at least max_run_bytes")
		if max_retained_runs < 0 or retention_seconds < 0:
			raise ValueError("retention limits cannot be negative")
		self.store = RunStore(os.path.join(work_root, "runs"))
		self.work_root = work_root
		self.tutorials_root = tutorials_root
		self.token = token
		self.command_timeout = command_timeout
		self.run_timeout = run_timeout
		self.solver_version = solver_version
		self.max_active_runs = int(max_active_runs)
		self.max_queued_runs = int(max_queued_runs)
		self.max_run_bytes = int(max_run_bytes)
		self.max_storage_bytes = int(max_storage_bytes)
		self.max_retained_runs = int(max_retained_runs)
		self.retention_seconds = float(retention_seconds)
		self._allow_unauthenticated = False
		self._pending: set[str] = set()
		self._run_queue: queue.Queue = queue.Queue(maxsize=self.max_active_runs + self.max_queued_runs)
		self._workers_started = False
		self._lock = threading.RLock()

	def submit(self, manifest: dict, requester: str = "") -> tuple:
		"""Validate + register a run; returns (run, created?). Idempotent."""
		clean = validate_manifest(manifest, known_cases=tuple(BUILTIN_CASES))
		key = idempotency_key(clean, requester)
		with self._lock:
			self._prune_retained()
			existing = self.store.find_by_key(key)
			if existing is not None:
				return existing, False
			if len(self._pending) >= self.max_active_runs + self.max_queued_runs:
				raise CapacityError("run queue is full; retry later")
			reserved = (len(self._pending) + 1) * self.max_run_bytes
			if self._storage_bytes() + reserved > self.max_storage_bytes:
				raise CapacityError("provider storage budget is exhausted; retry after retention cleanup")
			spec = get_case(clean["case"])
			run = Run(
				run_id=new_run_id(),
				case=clean["case"],
				idempotency_key=key,
				status="queued",
				solver=spec.solver,
				solver_version=self.solver_version,
				config_hash=config_hash(clean, self.solver_version),
				requester=requester,
				work_dir="",
			)
			run.work_dir = self.work_dir(run)
			# Stash the validated manifest on the run for the worker thread.
			run.result = {"manifest": clean}
			self.store.save(run)
			self._pending.add(run.run_id)
			self._start_workers()
			try:
				self._run_queue.put_nowait(run.run_id)
			except queue.Full as e:  # defensive: admission and insertion share the same lock
				self._pending.discard(run.run_id)
				self.store.delete(run.run_id)
				raise CapacityError("run queue is full; retry later") from e
			return run, True

	def _start_workers(self) -> None:
		if self._workers_started:
			return
		for index in range(self.max_active_runs):
			threading.Thread(
				target=self._worker_loop,
				name=f"foames-openfoam-{index + 1}",
				daemon=True,
			).start()
		self._workers_started = True

	def _worker_loop(self) -> None:
		while True:
			run_id = self._run_queue.get()
			try:
				self._execute(run_id)
			finally:
				with self._lock:
					self._pending.discard(run_id)
					self._prune_retained()
				self._run_queue.task_done()

	def _execute(self, run_id: str) -> None:
		with self._lock:
			run = self.store.load(run_id)
			if run is None or run.status != "queued":
				return
			run.set_status("running")
			# The run record is a file; the directory comes from the confined id, never the record.
			try:
				work_dir = self.work_dir(run)
			except (RunnerError, OSError) as e:
				run.error = str(e)
				run.set_status("failed")
				self.store.save(run)
				return
			run.work_dir = work_dir
			self.store.save(run)
		manifest = (run.result or {}).get("manifest") or {}
		params = manifest.get("params") or {}
		spec = get_case(run.case)
		try:
			result = run_case(
				spec,
				params,
				work_dir,
				tutorials_root=self.tutorials_root,
				command_timeout=self.command_timeout,
				run_timeout=self.run_timeout,
				max_work_bytes=self.max_run_bytes,
			)
			status = result.pop("status")
			run.result = {**(run.result or {}), **result}
			run.set_status(status if status in ("succeeded", "failed", "timed_out") else "failed")
			if status == "timed_out":
				run.error = "run exceeded the time budget"
			elif status == "failed" and result.get("reason"):
				run.error = str(result["reason"])
		except Cancelled:
			run.set_status("cancelled")
		except RunnerError as e:
			run.error = str(e)
			run.set_status("failed")
		except Exception as e:  # never leave a run stuck in running
			run.error = f"{type(e).__name__}: {e}"
			run.set_status("failed")
		with self._lock:
			self.store.save(run)

	def cancel(self, run_id: str) -> Run | None:
		with self._lock:
			run = self.store.load(run_id)
			if run is None:
				return None
			if run.status == "queued":
				run.set_status("cancelled")
			elif run.status == "running":
				try:
					directory = self.work_dir(run)
				except (RunnerError, OSError) as e:
					raise CancelError("the cancellation request could not be recorded") from e
				try:
					request_cancel(directory)
				except (RunnerError, OSError) as e:
					# The flag is renamed into place before its handle is written and closed; once it
					# exists the runner stops the run, so only a missing flag is a failed request.
					if not cancel_requested(directory):
						raise CancelError("the cancellation request could not be recorded") from e
			else:
				return run
			self.store.save(run)
			return run

	def _storage_bytes(self) -> int:
		total = 0
		for directory in (self.store.directory, os.path.join(self.work_root, "work")):
			for root, directories, files in os.walk(directory, followlinks=False):
				directories[:] = [
					name for name in directories if not os.path.islink(os.path.join(root, name))
				]
				for name in files:
					try:
						total += os.stat(os.path.join(root, name), follow_symlinks=False).st_size
					except OSError:
						continue
		return total

	def _prune_retained(self) -> None:
		terminal = [run for run in self.store.all() if run.finished_at is not None]
		terminal.sort(key=lambda run: (run.finished_at or run.created_at, run.run_id))
		now = time.time()
		expired = [
			run for run in terminal if now - (run.finished_at or run.created_at) > self.retention_seconds
		]
		remaining = [run for run in terminal if run not in expired]
		excess = max(0, len(remaining) - self.max_retained_runs)
		for run in [*expired, *remaining[:excess]]:
			entry = self._run_entry(run)
			try:
				if entry is not None and os.path.islink(entry):
					os.unlink(entry)  # a planted link: remove the link, never its target
				elif entry is not None:
					shutil.rmtree(entry)
			except FileNotFoundError:
				pass
			except OSError:
				continue
			self.store.delete(run.run_id)

	def work_dir(self, run: Run) -> str:
		"""The run's work directory, always derived from its id under the work root. The path
		stored on a run record is informational: records are files, so it is never trusted."""
		if not RUN_ID.fullmatch(run.run_id or ""):
			raise RunnerError(f"not a run id: {run.run_id!r}")
		root = os.path.realpath(os.path.join(os.path.abspath(self.work_root), "work"))
		expected = os.path.join(root, run.run_id)
		directory = os.path.realpath(expected)
		# realpath follows a link planted at the run id, so a linked run directory resolves
		# somewhere other than <work root>/work/<run id> and is refused.
		if directory != expected or not directory.startswith(root.rstrip(os.sep) + os.sep):
			raise RunnerError(f"run directory for {run.run_id} is not a plain directory under the work root")
		return directory

	def _run_entry(self, run: Run) -> str | None:
		"""The run id's entry under the work root, joined without resolving links (for removal)."""
		if not RUN_ID.fullmatch(run.run_id or ""):
			return None
		root = os.path.realpath(os.path.join(os.path.abspath(self.work_root), "work"))
		return os.path.join(root, run.run_id)

	def artifact_names(self, run: Run) -> list:
		try:
			directory = self.work_dir(run)
		except (RunnerError, OSError):
			return []
		return sorted(
			name
			for name in (run.result or {}).get("artifacts", [])
			if _regular_entry(os.path.join(directory, name)) is not None
		)

	def artifact_path(self, run: Run, name: str) -> str | None:
		"""Confine artifact reads to the run's work directory."""
		if not name or "/" in name or "\\" in name or name.startswith("."):
			return None
		try:
			directory = self.work_dir(run)
		except (RunnerError, OSError):
			return None
		path = os.path.abspath(os.path.join(directory, name))
		if os.path.commonpath([directory, path]) != directory or _regular_entry(path) is None:
			return None
		return path

	def open_artifact(self, run: Run, name: str):
		"""Open an artifact for reading, refusing links and entries swapped after the check.

		A case command can plant a link under an artifact's name, and the provider serves
		logs while the run is still going. The entry has to be a regular file in the run
		directory itself, and the opened handle has to be that same file: a nonzero
		identity that matches the checked entry, a single link (a hard link to a file
		elsewhere has more), and a path that still resolves to itself after the open.
		"""
		path = self.artifact_path(run, name)
		if path is None:
			return None
		expected = _regular_entry(path)
		if expected is None:
			return None
		try:
			fd = os.open(path, _ARTIFACT_READ_FLAGS)
		except OSError:
			return None
		try:
			opened = os.fstat(fd)
			same_file = _same_single_file(expected, opened) and _resolves_to_itself(path)
		except (OSError, ValueError):
			same_file = False
		if not same_file:
			os.close(fd)
			return None
		return os.fdopen(fd, "rb")


_ARTIFACT_READ_FLAGS = (
	os.O_RDONLY
	| getattr(os, "O_NOFOLLOW", 0)
	| getattr(os, "O_NONBLOCK", 0)
	| getattr(os, "O_BINARY", 0)
	| getattr(os, "O_CLOEXEC", 0)
)


def _copy_prefix(source, sink, size: int) -> None:
	"""Send the first size bytes, matching Content-Length while a running step's log keeps growing."""
	remaining = size
	while remaining > 0:
		chunk = source.read(min(remaining, 64 * 1024))
		if not chunk:
			break
		sink.write(chunk)
		remaining -= len(chunk)


def _regular_entry(path: str) -> os.stat_result | None:
	"""The entry's own status when it is a regular file; links, folders and devices give None."""
	try:
		info = os.lstat(path)
	except (OSError, ValueError):
		# ValueError covers embedded NUL characters and names the file system cannot encode.
		return None
	return info if stat.S_ISREG(info.st_mode) else None


def _same_single_file(expected: os.stat_result, opened: os.stat_result) -> bool:
	"""True when the handle is the checked regular file, identified by a real file id, with one link."""
	return (
		stat.S_ISREG(opened.st_mode)
		and bool(expected.st_ino)
		and (opened.st_dev, opened.st_ino) == (expected.st_dev, expected.st_ino)
		and opened.st_nlink == 1
	)


def _resolves_to_itself(path: str) -> bool:
	"""True when no link sits at the path, checked again after the open for systems without O_NOFOLLOW."""
	return os.path.normcase(os.path.realpath(path)) == os.path.normcase(path)


def bearer_token_matches(token: str, authorization: str) -> bool:
	"""Fail closed and compare bearer credentials without data-dependent string equality."""
	if not token or not token.strip():
		return False
	return hmac.compare_digest(
		(authorization or "").encode("utf-8"),
		("Bearer " + token).encode("utf-8"),
	)


def _loopback_host(host: str) -> bool:
	host = (host or "").strip().strip("[]")
	if host.lower() == "localhost":
		return True
	try:
		return ipaddress.ip_address(host).is_loopback
	except ValueError:
		return False


def validate_server_security(provider: Provider, host: str, allow_insecure_loopback: bool = False) -> bool:
	"""Validate the bind/auth combination; return whether explicit tokenless mode is active."""
	if provider.token and provider.token.strip():
		return False
	if allow_insecure_loopback and _loopback_host(host):
		return True
	if allow_insecure_loopback:
		raise ValueError("--allow-insecure-loopback is valid only with a loopback --host")
	raise ValueError(
		"a nonempty FOAMES_OPENFOAM_TOKEN is required; tokenless use needs --allow-insecure-loopback"
	)


def make_handler(provider: Provider):
	class Handler(BaseHTTPRequestHandler):
		server_version = "FoaMESOpenFOAM/1"

		def _send(self, status: int, payload: dict):
			body = json.dumps(payload).encode("utf-8")
			self.send_response(status)
			self.send_header("Content-Type", "application/json")
			self.send_header("Content-Length", str(len(body)))
			self.end_headers()
			self.wfile.write(body)

		def _auth_ok(self) -> bool:
			if provider._allow_unauthenticated:
				return True
			return bearer_token_matches(provider.token, self.headers.get("Authorization", ""))

		def _read_json(self) -> dict:
			length = int(self.headers.get("Content-Length") or 0)
			if length <= 0 or length > MAX_BODY:
				return {}
			try:
				return json.loads(self.rfile.read(length).decode("utf-8"))
			except ValueError:
				return {}

		def do_GET(self):
			path = urlsplit(self.path).path
			if path == "/health":
				return self._send(200, {"ok": True, "api": API_VERSION, "cases": list(BUILTIN_CASES)})
			if not self._auth_ok():
				return self._send(401, {"ok": False, "error": "unauthorized"})
			if path == "/cases":
				return self._send(
					200,
					{
						"ok": True,
						"cases": [
							{
								"name": s.name,
								"solver": s.solver,
								"description": s.description,
								"params": list(s.params),
							}
							for s in BUILTIN_CASES.values()
						],
					},
				)
			parts = [p for p in path.split("/") if p]
			if len(parts) == 2 and parts[0] == "runs":
				run = provider.store.load(unquote(parts[1]))
				return (
					self._send(200, {"ok": True, "run": run.to_dict()})
					if run
					else self._send(404, {"ok": False, "error": "not found"})
				)
			if len(parts) == 4 and parts[0] == "runs" and parts[2] == "artifacts":
				run = provider.store.load(unquote(parts[1]))
				if run is None:
					return self._send(404, {"ok": False, "error": "not found"})
				name = unquote(parts[3])
				artifact = provider.open_artifact(run, name)
				if artifact is None:
					return self._send(404, {"ok": False, "error": "artifact not found"})
				with artifact:
					size = os.fstat(artifact.fileno()).st_size
					self.send_response(200)
					self.send_header("Content-Type", "text/plain")
					self.send_header("Content-Length", str(size))
					self.end_headers()
					_copy_prefix(artifact, self.wfile, size)
				return
			if len(parts) == 3 and parts[0] == "runs" and parts[2] == "artifacts":
				run = provider.store.load(unquote(parts[1]))
				if run is None:
					return self._send(404, {"ok": False, "error": "not found"})
				return self._send(200, {"ok": True, "artifacts": provider.artifact_names(run)})
			self._send(404, {"ok": False, "error": "not found"})

		def do_POST(self):
			path = urlsplit(self.path).path
			if not self._auth_ok():
				return self._send(401, {"ok": False, "error": "unauthorized"})
			if path == "/runs":
				data = self._read_json()
				try:
					run, created = provider.submit(
						data.get("manifest") or {}, requester=str(data.get("requester") or "")
					)
				except ManifestError as e:
					return self._send(400, {"ok": False, "error": str(e)})
				except CapacityError as e:
					return self._send(503, {"ok": False, "error": str(e)})
				return self._send(
					202 if created else 200, {"ok": True, "run": run.to_dict(), "deduplicated": not created}
				)
			parts = [p for p in path.split("/") if p]
			if len(parts) == 3 and parts[0] == "runs" and parts[2] == "cancel":
				try:
					run = provider.cancel(unquote(parts[1]))
				except CancelError as e:
					return self._send(500, {"ok": False, "error": str(e)})
				return (
					self._send(200, {"ok": True, "run": run.to_dict()})
					if run
					else self._send(404, {"ok": False, "error": "not found"})
				)
			self._send(404, {"ok": False, "error": "not found"})

		@staticmethod
		def log_message(*args):
			# silenced: request logs are noise in tests and the worker journal
			pass

	return Handler


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
	"""Threading HTTP server with a fixed upper bound on request handlers."""

	daemon_threads = True

	def __init__(
		self,
		*args,
		max_request_threads: int = DEFAULT_MAX_REQUEST_THREADS,
		request_timeout: float = DEFAULT_REQUEST_TIMEOUT,
		**kwargs,
	):
		if max_request_threads < 1:
			raise ValueError("max_request_threads must be positive")
		if request_timeout <= 0:
			raise ValueError("request_timeout must be positive")
		self._request_slots = threading.BoundedSemaphore(max_request_threads)
		self._request_timeout = float(request_timeout)
		super().__init__(*args, **kwargs)

	def get_request(self):
		request, client_address = super().get_request()
		request.settimeout(self._request_timeout)
		return request, client_address

	def process_request(self, request, client_address):
		self._request_slots.acquire()
		try:
			super().process_request(request, client_address)
		except Exception:
			self._request_slots.release()
			raise

	def process_request_thread(self, request, client_address):
		try:
			super().process_request_thread(request, client_address)
		finally:
			self._request_slots.release()


def serve(
	provider: Provider,
	host: str = "127.0.0.1",
	port: int = 8765,
	*,
	allow_insecure_loopback: bool = False,
	max_request_threads: int = DEFAULT_MAX_REQUEST_THREADS,
	request_timeout: float = DEFAULT_REQUEST_TIMEOUT,
) -> None:
	provider._allow_unauthenticated = validate_server_security(provider, host, allow_insecure_loopback)
	server = BoundedThreadingHTTPServer(
		(host, port),
		make_handler(provider),
		max_request_threads=max_request_threads,
		request_timeout=request_timeout,
	)
	# Plain HTTP on loopback by default: put TLS in front (a reverse proxy) before binding wider.
	print(f"foames-openfoam provider on http://{host}:{port} (api v{API_VERSION})")  # NOSONAR
	try:
		server.serve_forever()
	finally:
		server.server_close()
		stop_all()  # runs execute on daemon threads: stop their solvers before the process exits
