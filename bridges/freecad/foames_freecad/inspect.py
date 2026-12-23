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

"""Document inspection orchestration, FreeCAD-free.

`inspect_document` enforces the guardrails (path allowlist, size cap, timeout,
no macro execution), runs the probe in the configured FreeCAD runtime through
an injectable runner, and returns a validated manifest. The default runner
spawns `freecad_probe.py` under FreeCAD's own Python; tests inject a fake.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import stat
import subprocess
import tempfile

from foames_freecad import manifest as manifest_mod
from foames_freecad import protocol
from foames_freecad.config import Config
from foames_freecad.manifest import Manifest, ManifestError

DOCUMENT_SUFFIX = ".FCStd"
SNAPSHOT_FALLBACK_NAME = "document.FCStd"
# FILE_ATTRIBUTE_REPARSE_POINT: Windows symlinks and junctions carry it.
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class InspectError(Exception):
	def __init__(self, code: str, message: str):
		super().__init__(message)
		self.code = code
		self.message = message


def check_path(path: str, config: Config) -> str:
	"""Resolve and confine `path`: .FCStd suffix, inside an allowed root, a real file."""
	candidate = _canonical_path(path)
	if not candidate.lower().endswith(DOCUMENT_SUFFIX.lower()):
		raise InspectError(protocol.ERR_PATH_REJECTED, "only .FCStd documents can be inspected")
	roots = [_canonical_path(root) for root in config.allowed_roots] if config.allowed_roots else []
	if roots:
		if not any(_within(candidate, root) for root in roots):
			raise InspectError(
				protocol.ERR_PATH_REJECTED,
				f"{candidate} is outside the configured allowed_roots",
			)
	else:
		# No roots configured: only the current directory and below.
		if not _within(candidate, _canonical_path(os.getcwd())):
			raise InspectError(protocol.ERR_PATH_REJECTED, f"{candidate} is outside the working directory")
	if not os.path.isfile(candidate):
		raise InspectError(protocol.ERR_DOCUMENT_UNREADABLE, f"{candidate} is not a readable file")
	return candidate


def _canonical_path(path: str) -> str:
	return os.path.realpath(os.path.abspath(os.path.expanduser(path)))


def _within(path: str, root: str) -> bool:
	path_cmp = os.path.normcase(path)
	root_cmp = os.path.normcase(root)
	try:
		return os.path.commonpath([path_cmp, root_cmp]) == root_cmp
	except ValueError:
		# Different drives on Windows, or otherwise incomparable paths.
		return False


def _document_roots(config: Config) -> list[str]:
	roots = config.allowed_roots or [os.getcwd()]
	return [_canonical_path(root) for root in roots]


def _open_nofollow(path: str, roots: list[str]) -> int:
	"""Open the canonical document without following path components at use time."""
	_require_confined(path, roots)
	if os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW") and os.path.isabs(path):
		directory_flags = os.O_RDONLY | os.O_NOFOLLOW
		if hasattr(os, "O_DIRECTORY"):
			directory_flags |= os.O_DIRECTORY
		if hasattr(os, "O_CLOEXEC"):
			directory_flags |= os.O_CLOEXEC
		# O_NONBLOCK: a FIFO swapped in at the name opens at once and the caller's regular-file
		# check refuses it, instead of the open waiting for a writer.
		file_flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
		if hasattr(os, "O_CLOEXEC"):
			file_flags |= os.O_CLOEXEC
		if hasattr(os, "O_BINARY"):
			file_flags |= os.O_BINARY
		parts = [part for part in path.split(os.sep) if part]
		if not parts:
			raise InspectError(protocol.ERR_DOCUMENT_UNREADABLE, f"{path} is not a readable file")
		current_fd = os.open(os.sep, directory_flags)
		try:
			for part in parts[:-1]:
				next_fd = os.open(part, directory_flags, dir_fd=current_fd)
				os.close(current_fd)
				current_fd = next_fd
			return os.open(parts[-1], file_flags, dir_fd=current_fd)
		finally:
			os.close(current_fd)
	return _open_verified(path, roots)


def _require_confined(path: str, roots: list[str]) -> None:
	"""Refuse a path that is not already canonical or that lies outside every allowed root."""
	canonical = _canonical_path(path)
	if os.path.normcase(canonical) != os.path.normcase(path) or not any(
		_within(canonical, root) for root in roots
	):
		raise InspectError(protocol.ERR_PATH_REJECTED, f"{path} could not be securely confined")


def _open_verified(path: str, roots: list[str]) -> int:
	"""Open where openat(2) is unavailable (Windows): refuse links and reparse points before the
	open, then confirm the opened handle is the same regular file, still inside an allowed root."""
	try:
		before = os.lstat(path)
	except OSError as e:
		raise InspectError(protocol.ERR_DOCUMENT_UNREADABLE, f"{path} is not a readable file: {e}") from e
	if not stat.S_ISREG(before.st_mode) or getattr(before, "st_file_attributes", 0) & _REPARSE_POINT:
		raise InspectError(protocol.ERR_PATH_REJECTED, f"{path} must be a regular file, not a link")
	canonical = _canonical_path(path)
	for root in roots:
		if canonical.startswith(root.rstrip(os.sep) + os.sep):
			break
	else:
		raise InspectError(protocol.ERR_PATH_REJECTED, f"{path} could not be securely confined")
	flags = (
		os.O_RDONLY
		| getattr(os, "O_BINARY", 0)
		| getattr(os, "O_NOINHERIT", 0)
		| getattr(os, "O_NONBLOCK", 0)
	)
	fd = os.open(canonical, flags)  # NOSONAR
	try:
		after = os.fstat(fd)
		if not stat.S_ISREG(after.st_mode):
			raise InspectError(protocol.ERR_PATH_REJECTED, f"{path} must be a regular file")
		actual = _descriptor_path(fd)
		# Windows reports a file id and volume serial for both the path and the handle; where a
		# filesystem reports none (zero), the final-path check below still applies.
		known = all((before.st_ino, after.st_ino, before.st_dev, after.st_dev))
		same_file = not known or (after.st_dev, after.st_ino) == (before.st_dev, before.st_ino)
		if not same_file or actual is None or not any(_within(actual, root) for root in roots):
			raise InspectError(protocol.ERR_PATH_REJECTED, f"{path} could not be securely confined")
	except BaseException:
		os.close(fd)
		raise
	return fd


def _descriptor_path(fd: int) -> str | None:
	"""Return the canonical path attached to a Windows file descriptor."""
	if os.name != "nt":
		return None
	try:
		import ctypes
		import msvcrt
		from ctypes import wintypes

		handle = msvcrt.get_osfhandle(fd)
		buffer = ctypes.create_unicode_buffer(32768)
		get_final_path = ctypes.windll.kernel32.GetFinalPathNameByHandleW
		get_final_path.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
		get_final_path.restype = wintypes.DWORD
		length = get_final_path(wintypes.HANDLE(handle), buffer, len(buffer), 0)
		if not length or length >= len(buffer):
			return None
		path = buffer.value
		if path.startswith("\\\\?\\UNC\\"):
			path = "\\\\" + path[8:]
		elif path.startswith("\\\\?\\"):
			path = path[4:]
		return _canonical_path(path)
	except (AttributeError, ImportError, OSError, ValueError):
		return None


@contextlib.contextmanager
def _snapshot_document(path: str, config: Config):
	"""Yield an immutable-by-path private copy from a securely opened document."""
	try:
		fd = _open_nofollow(path, _document_roots(config))
	except OSError as e:
		raise InspectError(protocol.ERR_DOCUMENT_UNREADABLE, f"{path} is not a readable file: {e}") from e
	try:
		info = os.fstat(fd)
		if not stat.S_ISREG(info.st_mode):
			raise InspectError(protocol.ERR_DOCUMENT_UNREADABLE, f"{path} is not a regular file")
		if info.st_size > config.max_bytes:
			raise InspectError(
				protocol.ERR_TOO_LARGE,
				f"{path} is {info.st_size} bytes; the limit is {config.max_bytes}",
			)
		with tempfile.TemporaryDirectory(prefix="foames-freecad-") as directory:
			snapshot = _snapshot_path(directory, path)
			digest = hashlib.sha256()
			size = 0
			with os.fdopen(fd, "rb", closefd=False) as source, _create_private(snapshot) as target:
				while True:
					chunk = source.read(min(1024 * 1024, config.max_bytes + 1 - size))
					if not chunk:
						break
					size += len(chunk)
					if size > config.max_bytes:
						raise InspectError(
							protocol.ERR_TOO_LARGE,
							f"{path} exceeds the limit of {config.max_bytes} bytes",
						)
					target.write(chunk)
					digest.update(chunk)
			if size == 0:
				raise InspectError(protocol.ERR_DOCUMENT_UNREADABLE, f"{path} is empty")
			yield snapshot, size, digest.hexdigest()
	finally:
		os.close(fd)


def _snapshot_path(directory: str, source: str) -> str:
	"""Name the private copy after the source document (FreeCAD shows it as the label), keeping
	only a plain .FCStd file name and confining the result to the private directory."""
	name = os.path.basename(source)
	plain = name not in ("", ".", "..") and not any(sep in name for sep in ("/", "\\", "\0"))
	if not plain or not name.lower().endswith(DOCUMENT_SUFFIX.lower()):
		name = SNAPSHOT_FALLBACK_NAME
	root = os.path.realpath(directory)
	snapshot = os.path.realpath(os.path.join(root, name))
	if os.path.dirname(snapshot) != root:
		raise InspectError(protocol.ERR_PATH_REJECTED, f"{source} has an unsafe document name")
	return snapshot


def _create_private(path: str):
	"""Create `path` for writing: owner-only, never an existing file, never through a link."""
	flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
	for extra in ("O_NOFOLLOW", "O_CLOEXEC", "O_BINARY", "O_NOINHERIT"):
		flags |= getattr(os, extra, 0)
	return os.fdopen(os.open(path, flags, 0o600), "wb")


def check_size(path: str, config: Config) -> int:
	size = os.path.getsize(path)
	if size > config.max_bytes:
		raise InspectError(
			protocol.ERR_TOO_LARGE,
			f"{path} is {size} bytes; the limit is {config.max_bytes}",
		)
	if size == 0:
		raise InspectError(protocol.ERR_DOCUMENT_UNREADABLE, f"{path} is empty")
	return size


def subprocess_runner(config: Config):
	"""The real runner: `freecad_python freecad_probe.py <doc>` -> (stdout, stderr)."""
	python = config.freecad_python or shutil.which("freecadcmd") or "freecadcmd"

	def run(path: str, timeout: float):
		cmd = [python, config.probe(), path]
		try:
			proc = subprocess.run(
				cmd,
				capture_output=True,
				text=True,
				timeout=timeout,
				check=False,
			)
		except FileNotFoundError as e:
			raise InspectError(protocol.ERR_FREECAD_MISSING, f"FreeCAD runtime not found: {python}") from e
		except subprocess.TimeoutExpired as e:
			raise InspectError(protocol.ERR_TIMEOUT, f"inspection exceeded {timeout}s") from e
		return proc.stdout, proc.stderr, proc.returncode

	return run


def inspect_document(path: str, config: Config, runner=None) -> Manifest:
	"""Inspect one .FCStd and return its manifest. Read-only: the source is never modified."""
	resolved = check_path(path, config)
	runner = runner or subprocess_runner(config)
	with _snapshot_document(resolved, config) as (snapshot, size, digest):
		try:
			stdout, stderr, code = runner(snapshot, config.timeout_seconds)
		except InspectError:
			raise
		except Exception as e:
			raise InspectError(protocol.ERR_INTERNAL, f"probe failed: {e}") from e
		if code != 0:
			raise InspectError(protocol.ERR_DOCUMENT_UNREADABLE, _probe_error(stderr, stdout))
		try:
			payload = json.loads(stdout)
		except ValueError as e:
			raise InspectError(protocol.ERR_DOCUMENT_UNREADABLE, f"probe did not return JSON: {e}") from e
		if not isinstance(payload, dict):
			raise InspectError(protocol.ERR_DOCUMENT_UNREADABLE, "probe did not return a JSON object")
		probe_digest = payload.get("sha256")
		if probe_digest is not None and probe_digest != digest:
			raise InspectError(
				protocol.ERR_DOCUMENT_UNREADABLE, "probe reported a mismatched document digest"
			)
		payload["sha256"] = digest
		try:
			return manifest_mod.build_manifest(resolved, payload, byte_size=size)
		except ManifestError as e:
			raise InspectError(protocol.ERR_INTERNAL, f"bad manifest: {e}") from e


def _probe_error(stderr: str, stdout: str) -> str:
	tail = (stderr or stdout or "").strip().splitlines()
	return tail[-1][:500] if tail else "the FreeCAD probe failed"


def document_digest(path: str) -> str:
	return manifest_mod.sha256_file(path)


def health(config: Config, runner=None) -> dict:
	"""Report whether a FreeCAD runtime answers, without touching any document."""
	if runner is not None:
		stdout, _, code = runner("", 15.0)
		if code != 0:
			return {"available": False, "detail": "probe exited nonzero"}
		try:
			payload = json.loads(stdout)
		except ValueError:
			return {"available": False, "detail": "probe did not return JSON"}
		return {
			"available": True,
			**{k: payload.get(k) for k in ("freecad_version", "python_version") if payload.get(k)},
		}
	python = config.freecad_python or shutil.which("freecadcmd") or "freecadcmd"
	try:
		proc = subprocess.run([python, "--version"], capture_output=True, text=True, timeout=15, check=False)
	except FileNotFoundError:
		return {"available": False, "detail": f"FreeCAD runtime not found: {python}"}
	except subprocess.TimeoutExpired:
		return {"available": False, "detail": "FreeCAD --version timed out"}
	text = (proc.stdout or proc.stderr or "").strip()
	return {"available": proc.returncode == 0, "detail": text[:300]}
