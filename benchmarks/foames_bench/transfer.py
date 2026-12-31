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


"""Move a task workspace into an Inspect AI sandbox and the agent's finished tree back out.

The host prepares the workspace from the FoaMES checkout and keeps it. The sandbox receives a
packed copy; the hidden tests, reference solutions and the checkout itself stay on the host. When
the agent stops, only its working tree comes back: the returned archive is checked member by member
and the host's own Git directory and harness files replace whatever the agent left there, so the
grader never runs Git against configuration the agent wrote."""

import gzip
import io
import os
import shutil
import subprocess
import tarfile
import zlib
from pathlib import Path, PurePosixPath, PureWindowsPath

from foames_bench import workspace

# Kept from the host's copy of the workspace; the agent's versions are ignored.
HOST_OWNED = (".git", ".foames-bench")
# A returned archive larger than this is refused before the host reads it. Inspect's sandbox
# read_file() refuses files over 100 MiB by default, so the cap stays below that.
MAX_RETURN_BYTES = 96 << 20
# A returned tree that unpacks to more than this is refused part way through.
MAX_UNPACKED_BYTES = 1 << 30
# What a damaged or truncated gzip tar raises while it is opened, iterated or read.
_DECODE_ERRORS = (tarfile.TarError, EOFError, zlib.error, gzip.BadGzipFile)


class TransferError(RuntimeError):
	"""The archive coming back from the sandbox breaks a rule and was not unpacked."""


def pack(directory: Path, *, exclude: tuple[str, ...] = ()) -> bytes:
	"""A gzip tar of the directory's contents, members relative to it. Links are stored as links."""
	directory = Path(directory)
	buffer = io.BytesIO()
	with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
		for entry in sorted(directory.iterdir()):
			if entry.name in exclude:
				continue
			archive.add(entry, arcname=entry.name, recursive=True)
	return buffer.getvalue()


def _member_parts(name: str) -> tuple[str, ...]:
	if name.startswith("./"):
		name = name[2:]
	path = PurePosixPath(name)
	if name in ("", ".") or "\\" in name or path.is_absolute() or PureWindowsPath(name).drive:
		raise TransferError(f"unsafe path in the returned workspace: {name!r}")
	parts = tuple(p for p in path.parts if p != ".")
	if not parts or any(p == ".." for p in parts):
		raise TransferError(f"unsafe path in the returned workspace: {name!r}")
	return parts


def _check_link(parts: tuple[str, ...], linkname: str) -> None:
	"""A symbolic link must point at a relative path that stays inside the workspace."""
	link = PurePosixPath(linkname)
	if not linkname or "\\" in linkname or link.is_absolute() or PureWindowsPath(linkname).drive:
		raise TransferError(f"link {'/'.join(parts)!r} points outside the workspace: {linkname!r}")
	depth = len(parts) - 1
	for part in link.parts:
		if part == "..":
			depth -= 1
			if depth < 0:
				raise TransferError(f"link {'/'.join(parts)!r} points outside the workspace: {linkname!r}")
		elif part != ".":
			depth += 1


def unpack(data: bytes, destination: Path, *, skip: tuple[str, ...] = HOST_OWNED) -> list[str]:
	"""Unpack an archive from the sandbox into destination. Regular files, directories and
	in-tree symbolic links only; top-level names in `skip` are dropped. Returns the dropped names."""
	if len(data) > MAX_RETURN_BYTES:
		raise TransferError(f"the returned workspace is {len(data)} bytes, over {MAX_RETURN_BYTES}")
	destination = Path(destination)
	destination.mkdir(parents=True, exist_ok=True)
	dropped: set[str] = set()
	try:
		with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as archive:
			_unpack_members(archive, destination, skip, dropped)
	except _DECODE_ERRORS as error:
		raise TransferError(f"the returned workspace is not a readable tar archive: {error!r}") from error
	_check_resolved_links(destination)
	return sorted(dropped)


def _unpack_members(
	archive: tarfile.TarFile, destination: Path, skip: tuple[str, ...], dropped: set[str]
) -> None:
	total = 0
	for member in archive:
		# GNU tar run on "." stores the root itself as "./"; it carries nothing to unpack.
		if member.isdir() and member.name.rstrip("/") in ("", "."):
			continue
		parts = _member_parts(member.name)
		if parts[0] in skip:
			dropped.add(parts[0])
			continue
		# A Git directory deeper in the tree is the agent's own repository: Git would refuse to
		# record it, or record only a link to it, so it is dropped like the top-level one.
		if ".git" in parts[1:]:
			dropped.add("/".join(parts[: parts.index(".git", 1) + 1]))
			continue
		target = destination.joinpath(*parts)
		# Never write through a link that an earlier member created.
		for depth in range(1, len(parts)):
			if destination.joinpath(*parts[:depth]).is_symlink():
				raise TransferError(f"{member.name!r} would be written through a link")
		total += _write_member(archive, member, parts, target, total)


def _check_resolved_links(destination: Path) -> None:
	"""Every unpacked link, with any chain of links it passes through resolved, must land inside
	destination. The per-member check reads link text only, and links that pass through other links
	can still lead out of the tree once the whole archive is on disk."""
	root = Path(os.path.realpath(destination))
	for directory, dirnames, filenames in os.walk(destination):
		for name in dirnames + filenames:
			path = Path(directory, name)
			if path.is_symlink() and not Path(os.path.realpath(path)).is_relative_to(root):
				relative = path.relative_to(destination).as_posix()
				raise TransferError(f"link {relative!r} resolves outside the workspace")


def _write_member(archive: tarfile.TarFile, member: tarfile.TarInfo, parts, target: Path, total: int) -> int:
	"""Write one checked member at target; returns the bytes written, which count toward the cap."""
	if member.isdir():
		target.mkdir(parents=True, exist_ok=True)
		return 0
	if member.issym():
		_check_link(parts, member.linkname)
		if target.exists() or target.is_symlink():
			raise TransferError(f"{member.name!r} would replace an existing path with a link")
		target.parent.mkdir(parents=True, exist_ok=True)
		target.symlink_to(member.linkname)
		return 0
	if not member.isfile():
		raise TransferError(f"unsupported entry in the returned workspace: {member.name!r}")
	if total + member.size > MAX_UNPACKED_BYTES:
		raise TransferError(f"the returned workspace unpacks to over {MAX_UNPACKED_BYTES} bytes")
	target.parent.mkdir(parents=True, exist_ok=True)
	if target.is_symlink() or target.is_dir():
		raise TransferError(f"{member.name!r} would replace a link or a directory")
	source = archive.extractfile(member)
	if source is None:
		raise TransferError(f"cannot read {member.name!r} from the returned workspace")
	with source, target.open("wb") as output:
		shutil.copyfileobj(source, output)
	os.chmod(target, (member.mode & 0o755) | 0o600)
	return member.size


def rebuild(host_workspace: Path, returned: bytes, destination: Path) -> Path:
	"""The tree to grade: the agent's returned files, with the host's Git directory and harness files
	copied from the prepared workspace. `destination` must not exist yet."""
	host_workspace, destination = Path(host_workspace), Path(destination)
	destination.mkdir(parents=True)
	unpack(returned, destination)
	for name in HOST_OWNED:
		source = host_workspace / name
		if source.is_dir():
			shutil.copytree(source, destination / name, symlinks=True)
	return destination


def collect(graded: Path) -> dict:
	"""What the agent changed in the rebuilt tree (workspace.collect). Git refusing the agent's tree
	is the agent's outcome, so it is raised as a TransferError."""
	try:
		return workspace.collect(graded)
	except subprocess.CalledProcessError as error:
		detail = (error.stderr or "").strip()[-500:] or f"exit status {error.returncode}"
		raise TransferError(f"Git could not record the returned workspace: {detail}") from error
