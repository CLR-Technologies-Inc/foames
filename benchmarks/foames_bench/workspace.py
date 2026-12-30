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

"""A clean copy of FoaMES for one run. The copy comes from the committed Git tree and leaves out
benchmarks/ (so the hidden tests and reference solutions stay out of the agent's reach) and the
original git history (so the task's setup cannot be read back from a diff). It gets a one-commit
git repository of its own, so the agent can use git and the grader can take the patch."""

import io
import os
import shutil
import stat
import subprocess
import tarfile
from pathlib import Path, PurePosixPath, PureWindowsPath

from foames_bench.paths import STUBS_DIR

EXCLUDE = {
	".git",
	".foames-bench",
	".worktrees",
	"worktrees",
	"benchmarks",
	"node_modules",
	"__pycache__",
	".venv",
	"runs",
	".pytest_cache",
}
SENSITIVE_NAMES = {
	".env",
	".netrc",
	".pypirc",
	"common_site_config.json",
	"mcp_config.local.json",
	"site_config.json",
}
SENSITIVE_DIRECTORIES = {"credentials", "secrets", "sites"}
SENSITIVE_SUFFIXES = {".crt", ".jks", ".key", ".p12", ".pfx", ".pem", ".secret"}
# PEM headers of private keys. Built from parts so secret scanners do not read this list as a key.
PRIVATE_KEY_HEADERS = tuple(
	b"-----BEGIN " + kind + b"PRIVATE KEY-----" for kind in (b"", b"ENCRYPTED ", b"RSA ", b"EC ", b"OPENSSH ")
)
# Written by create(); a non-empty directory without it is never cleared.
OWNER_MARKER = Path(".foames-bench") / "workspace-owner"
OWNER_TEXT = "foames-bench workspace; create() may clear this directory\n"
GIT = [
	shutil.which("git") or "git",
	"-c",
	"user.name=foames-bench",
	"-c",
	"user.email=bench@localhost",
	"-c",
	"commit.gpgsign=false",
	"-c",
	"core.longpaths=true",
]


def _git(workspace: Path, *args: str, check: bool = True) -> str:
	# Agents can leave files that are not UTF-8; their bytes show as U+FFFD in the patch rather than
	# failing the decode, so the rest of the change is still recorded and graded.
	result = subprocess.run(
		[*GIT, *args],
		cwd=workspace,
		capture_output=True,
		text=True,
		encoding="utf-8",
		errors="replace",
		check=check,
	)
	return result.stdout


def _git_root(path: Path) -> Path:
	result = subprocess.run(
		[*GIT, "rev-parse", "--show-toplevel"],
		cwd=path,
		capture_output=True,
		text=True,
		check=False,
	)
	if result.returncode != 0:
		detail = result.stderr.strip() or "not a Git checkout"
		raise SystemExit(f"Cannot identify the committed benchmark tree for {path}: {detail}")
	return Path(result.stdout.strip()).resolve()


def _archive(repo: Path, path: PurePosixPath | None = None) -> tarfile.TarFile:
	args = [*GIT, "archive", "--format=tar", "HEAD"]
	if path is not None:
		args.extend(["--", path.as_posix()])
	result = subprocess.run(args, cwd=repo, capture_output=True, check=False)
	if result.returncode != 0:
		detail = result.stderr.decode("utf-8", errors="replace").strip() or "git archive failed"
		raise SystemExit(f"Cannot prepare a workspace from committed HEAD in {repo}: {detail}")
	try:
		return tarfile.open(fileobj=io.BytesIO(result.stdout), mode="r:")
	except tarfile.TarError as error:
		raise SystemExit(f"Git produced an invalid archive for committed HEAD in {repo}: {error}") from error


def _archive_member_path(name: str) -> PurePosixPath:
	path = PurePosixPath(name)
	if (
		name in ("", ".")
		or "\\" in name
		or path.is_absolute()
		or PureWindowsPath(name).drive
		or any(part in ("", ".", "..") for part in path.parts)
	):
		raise SystemExit(f"Committed HEAD contains an unsafe archive path: {name!r}")
	return path


def _safe_link_target(root: Path, target: Path, linkname: str) -> None:
	link = PurePosixPath(linkname)
	windows_link = PureWindowsPath(linkname)
	if linkname in ("", ".") or "\\" in linkname or link.is_absolute() or windows_link.drive:
		raise SystemExit(f"Committed HEAD contains an unsafe link target: {linkname!r}")
	depth = len(target.parent.relative_to(root).parts)
	for part in link.parts:
		if part in ("", "."):
			continue
		if part == "..":
			depth -= 1
			if depth < 0:
				raise SystemExit(f"Committed HEAD contains a link outside the workspace: {linkname!r}")
		else:
			depth += 1


def _extract_archive(
	archive: tarfile.TarFile,
	destination: Path,
	*,
	prefix: PurePosixPath | None = None,
	exclude_workspace_paths: bool = False,
) -> None:
	for member in archive:
		relative = _archive_member_path(member.name)
		if prefix is not None:
			try:
				relative = relative.relative_to(prefix)
			except ValueError:
				continue
		if exclude_workspace_paths and (
			any(part in EXCLUDE for part in relative.parts) or relative.name.endswith(".pyc")
		):
			continue
		if relative.name.endswith(".pyc") or any(part == "__pycache__" for part in relative.parts):
			continue
		target = destination.joinpath(*relative.parts)
		if member.isdir():
			target.mkdir(parents=True, exist_ok=True)
		elif member.isfile():
			target.parent.mkdir(parents=True, exist_ok=True)
			source = archive.extractfile(member)
			if source is None:
				raise SystemExit(f"Cannot read {member.name!r} from the committed Git archive")
			with source, target.open("wb") as output:
				shutil.copyfileobj(source, output)
			os.chmod(target, member.mode & 0o777)
		elif member.issym():
			target.parent.mkdir(parents=True, exist_ok=True)
			_safe_link_target(destination, target, member.linkname)
			target.symlink_to(member.linkname)
		else:
			raise SystemExit(f"Committed HEAD contains an unsupported archive entry: {member.name!r}")


def copy_frozen_stubs(destination: Path) -> None:
	"""Export the Frappe stubs from the benchmark's committed tree."""
	destination = _destination_without_links(destination)
	benchmark_repo = _git_root(STUBS_DIR)
	try:
		stubs = PurePosixPath(STUBS_DIR.relative_to(benchmark_repo).as_posix())
	except ValueError as error:
		raise SystemExit(f"The benchmark stubs are outside their Git checkout: {STUBS_DIR}") from error
	with _archive(benchmark_repo, stubs) as archive:
		_extract_archive(archive, destination, prefix=stubs)


def _copy_frozen_inputs(repo: Path, workspace: Path) -> None:
	"""Materialise only committed files from the target and benchmark checkouts."""
	with _archive(repo) as archive:
		_extract_archive(archive, workspace, exclude_workspace_paths=True)
	copy_frozen_stubs(workspace / ".foames-bench" / "stubs")


def _sensitive_path(path: Path) -> bool:
	parts = tuple(part.lower() for part in path.parts)
	name = parts[-1]
	if any(part in SENSITIVE_DIRECTORIES for part in parts):
		return True
	if name in SENSITIVE_NAMES or name.startswith(("id_rsa", "id_ed25519")):
		return True
	if name.startswith(".env.") and name != ".env.example":
		return True
	return Path(name).suffix in SENSITIVE_SUFFIXES


def _starts_with_private_key(path: Path) -> bool:
	with path.open("rb") as source:
		start = source.read(4096).lstrip(b"\xef\xbb\xbf \t\r\n")
	return start.startswith(PRIVATE_KEY_HEADERS)


def _reject_sensitive_material(workspace: Path) -> None:
	"""Fail before the workspace is committed or handed to an agent if secret-like material remains."""
	hits = []
	for root, directories, files in os.walk(workspace, followlinks=False):
		root_path = Path(root)
		for name in tuple(directories):
			relative = (root_path / name).relative_to(workspace)
			if _sensitive_path(relative):
				hits.append(relative.as_posix())
				directories.remove(name)
		for name in files:
			path = root_path / name
			relative = path.relative_to(workspace)
			if _sensitive_path(relative):
				hits.append(relative.as_posix())
			elif not _is_link(path) and _starts_with_private_key(path):
				hits.append(relative.as_posix())
	if hits:
		listed = ", ".join(sorted(set(hits))[:20])
		raise SystemExit(
			"Refusing to expose sensitive material to a benchmark agent; remove it from committed "
			f"HEAD or the task setup: {listed}"
		)


def _remove_readonly(function, path, exc_info):
	"""Git objects are read-only on Windows, even in a disposable task workspace."""
	if not isinstance(exc_info[1], PermissionError):
		raise exc_info[1]
	mode = os.lstat(path).st_mode
	# Never follow a link or change directory permissions to recover from an unrelated error.
	if function not in (os.unlink, os.remove) or not stat.S_ISREG(mode):
		raise exc_info[1]
	os.chmod(path, mode | stat.S_IWUSR)
	function(path)


def _require_harness_owned(workspace: Path) -> None:
	"""Refuse to clear a directory that holds files unless this harness wrote it. The marker sits in
	.foames-bench, which collect() leaves out of the patch, and holds a fixed text so an unrelated
	file of the same name does not qualify."""
	if not any(workspace.iterdir()):
		return
	marker = workspace / OWNER_MARKER
	try:
		owned = (
			not _is_link(marker.parent)
			and not _is_link(marker)
			and marker.is_file()
			and marker.read_text(encoding="utf-8") == OWNER_TEXT
		)
	except (OSError, UnicodeDecodeError):
		owned = False
	if not owned:
		raise SystemExit(
			f"{workspace} already holds files that foames-bench did not prepare; choose a new or "
			"empty directory, or remove its contents yourself"
		)


def _is_link(path: Path) -> bool:
	"""A symlink, or a Windows junction or other reparse point, which is_symlink() does not report."""
	try:
		info = path.lstat()
	except (FileNotFoundError, NotADirectoryError):
		return False
	return stat.S_ISLNK(info.st_mode) or bool(
		getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
	)


def _unlink(path: Path) -> None:
	"""Remove a file or a link without following it; read-only files are made writable first."""
	try:
		path.unlink()
	except (IsADirectoryError, PermissionError):
		if _is_link(path):
			os.rmdir(path)  # A directory junction: removes the link, never the target.
			return
		mode = os.lstat(path).st_mode
		if not stat.S_ISREG(mode):
			raise
		os.chmod(path, mode | stat.S_IWUSR)
		path.unlink()


def _write_marker(workspace: Path) -> None:
	"""Write the ownership marker inside the workspace itself, never through a link."""
	marker = workspace / OWNER_MARKER
	if _is_link(marker.parent):
		raise OSError(f"{marker.parent} is a link")
	marker.parent.mkdir(exist_ok=True)
	if _is_link(marker):
		_unlink(marker)
	elif marker.is_file():
		os.chmod(marker, os.lstat(marker).st_mode | stat.S_IWUSR)
	marker.write_text(OWNER_TEXT, encoding="utf-8")


def _clear(directory: Path, keep: Path) -> None:
	"""Remove everything under directory except keep and the directories that lead to it. Links
	and junctions are removed themselves; their targets are never entered."""
	for child in directory.iterdir():
		if child == keep:
			continue
		if _is_link(child) or not child.is_dir():
			_unlink(child)
		elif keep.is_relative_to(child):
			_clear(child, keep)
		else:
			shutil.rmtree(child, onerror=_remove_readonly)


def discard(workspace: Path) -> None:
	"""Remove a finished workspace, read-only Git objects included. If anything is left behind,
	the ownership marker is put back so a later prepare into the same directory can clear it.
	A link left at the marker's folder gets no marker, so that directory is never cleared."""
	shutil.rmtree(workspace, onerror=_discard_error)
	if workspace.is_dir() and not _is_link(workspace):
		try:
			_write_marker(workspace)
		except OSError:
			pass


def _discard_error(function, path, exc_info):
	try:
		_remove_readonly(function, path, exc_info)
	except OSError:
		pass


def _destination_without_links(destination: Path) -> Path:
	"""Validate the operator's lexical path before resolving or clearing its destination."""
	destination = destination.expanduser()
	if not destination.is_absolute():
		if destination.drive:
			raise SystemExit("Use an absolute workspace path or a relative path without a drive")
		destination = Path.cwd() / destination
	entry = Path(destination.anchor)
	for part in ("", *destination.parts[1:]):
		# Check a component before consuming a following '..'. Otherwise a link in link/../output
		# disappears during normalization and can redirect the directory that would be cleared.
		entry = entry.parent if part == ".." else entry / part
		try:
			info = entry.lstat()
		except (FileNotFoundError, NotADirectoryError):
			continue
		if stat.S_ISLNK(info.st_mode) or (
			getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
		):
			raise SystemExit(
				f"The workspace path contains a symlink or reparse point: {entry}; choose its real path"
			)
	return destination.resolve()


def create(repo: Path, workspace: Path, task) -> Path:
	"""Copy committed HEAD, apply the task's setup, and commit the starting point."""
	repo, workspace = repo.resolve(), _destination_without_links(workspace)
	if workspace == repo or repo.is_relative_to(workspace):
		raise SystemExit("The workspace cannot be the source checkout or an ancestor of it")
	if (workspace / ".git").is_file() or (workspace / ".git").is_symlink():
		raise SystemExit("The workspace is an existing linked checkout; choose a new directory inside it")
	if workspace.is_relative_to(repo):
		inside = workspace.relative_to(repo).parts
		if not inside or inside[0] not in EXCLUDE:
			raise SystemExit(
				f"{workspace} is inside the FoaMES checkout and would be copied into itself; "
				"put run directories outside it, under benchmarks/runs, or under .worktrees"
			)
	# Clear the directory rather than remove it, so a sandbox's working directory can be prepared
	# in place. Only an empty directory or one this harness prepared before is ever cleared.
	workspace.mkdir(parents=True, exist_ok=True)
	_require_harness_owned(workspace)
	# The marker is written before anything is cleared or copied and kept while clearing, so a
	# prepare that fails part way leaves a directory the next prepare recognises and clears.
	try:
		_write_marker(workspace)
	except OSError as error:
		raise SystemExit(f"Cannot mark {workspace} as a foames-bench workspace: {error}") from error
	_clear(workspace, keep=workspace / OWNER_MARKER)
	_copy_frozen_inputs(repo, workspace)
	setup = task.module("setup")
	if setup:
		setup.setup(workspace)
	_reject_sensitive_material(workspace)
	_git(workspace, "init", "-q", "-b", "main")
	_git(workspace, "config", "core.longpaths", "true")
	_git(workspace, "add", "-A")
	_git(workspace, "commit", "-q", "-m", "Task start")
	_git(workspace, "tag", "task-start")
	return workspace


def collect(workspace: Path) -> dict:
	"""What the agent changed since the task started: the patch and the touched paths. Agents that
	commit and agents that leave changes in the working tree are treated alike."""
	_git(workspace, "add", "-A")
	# .foames-bench holds the harness's own files (prompt, Frappe stub, grading staging).
	paths = ["--", ".", ":(exclude)*.pyc", ":(exclude).foames-bench"]
	patch = _git(workspace, "diff", "--cached", "task-start", *paths)
	names = _git(workspace, "diff", "--cached", "--name-status", "task-start", *paths).splitlines()
	changed = []
	for line in names:
		parts = line.split("\t")
		if len(parts) >= 2:
			changed.append({"status": parts[0][0], "path": parts[-1]})
	return {"patch": patch, "changed": changed}
