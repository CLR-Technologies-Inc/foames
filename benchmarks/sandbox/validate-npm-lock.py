#!/usr/bin/env python3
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

"""Reject npm inputs that are not an exact, integrity-locked dependency graph."""

from __future__ import annotations

import base64
import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import NoReturn
from urllib.parse import urlsplit

MANIFEST_NAME = "package.json"
LOCK_NAME = "package-lock.json"
# A lock for a handful of agent CLIs stays far below this; anything larger is refused unread.
MAX_INPUT_BYTES = 16 * 1024 * 1024
EXACT_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")


def fail(message: str) -> NoReturn:
	raise SystemExit(f"unsafe npm agent lock: {message}")


def lock_directory(path: str) -> Path:
	"""Return the canonical lock directory, refusing a symlinked or missing directory."""
	candidate = Path(os.path.abspath(path))
	if candidate.is_symlink():
		fail("the lock directory may not be a symbolic link")
	directory = Path(os.path.realpath(candidate))
	if not directory.is_dir():
		fail("the lock directory does not exist")
	return directory


def read_json(directory: Path, name: str) -> dict:
	"""Read one fixed-name JSON file from `directory`, without following a symlink at the name."""
	if name not in (MANIFEST_NAME, LOCK_NAME):
		fail(f"unexpected input file {name!r}")
	path = os.path.join(directory, name)
	if os.path.commonpath([directory, os.path.realpath(path)]) != str(directory):
		fail(f"{name} must be a regular file inside the lock directory")
	# O_NONBLOCK lets a FIFO at the name open at once, so the regular-file check below refuses it
	# instead of the open waiting for a writer.
	flags = (
		os.O_RDONLY
		| getattr(os, "O_NOFOLLOW", 0)
		| getattr(os, "O_CLOEXEC", 0)
		| getattr(os, "O_BINARY", 0)
		| getattr(os, "O_NONBLOCK", 0)
	)
	try:
		fd = os.open(path, flags)  # NOSONAR
	except OSError as exc:
		fail(f"cannot open {name}: {exc.strerror or exc}")
	with os.fdopen(fd, "rb") as handle:
		info = os.fstat(handle.fileno())
		if not stat.S_ISREG(info.st_mode):
			fail(f"{name} must be a regular file inside the lock directory")
		if info.st_size > MAX_INPUT_BYTES:
			fail(f"{name} exceeds {MAX_INPUT_BYTES} bytes")
		raw = handle.read(MAX_INPUT_BYTES + 1)
	if len(raw) > MAX_INPUT_BYTES:
		fail(f"{name} exceeds {MAX_INPUT_BYTES} bytes")
	try:
		value = json.loads(raw.decode("utf-8"))
	except (UnicodeError, json.JSONDecodeError) as exc:
		fail(f"cannot read {name}: {exc}")
	if not isinstance(value, dict):
		fail(f"{name} must contain a JSON object")
	return value


def exact_dependencies(value: object, source: str) -> dict[str, str]:
	if not isinstance(value, dict):
		fail(f"{source} dependencies must be an object")
	for name, version in value.items():
		if not isinstance(name, str) or not isinstance(version, str) or not EXACT_VERSION.fullmatch(version):
			fail(f"{source} dependency {name!r} must use one exact semantic version")
	return {str(name): str(version) for name, version in value.items()}


def validate_integrity(package: str, value: object) -> None:
	if not isinstance(value, str) or not value.startswith("sha512-") or " " in value:
		fail(f"{package} must have one SHA-512 integrity value")
	try:
		digest = base64.b64decode(value.removeprefix("sha512-"), validate=True)
	except ValueError:  # binascii.Error is a ValueError
		fail(f"{package} has malformed SHA-512 integrity")
	if len(digest) != 64:
		fail(f"{package} has malformed SHA-512 integrity")


def validate_resolved(package: str, value: object) -> None:
	if not isinstance(value, str):
		fail(f"{package} has no resolved archive")
	resolved = urlsplit(value)
	if (
		resolved.scheme != "https"
		or not resolved.hostname
		or resolved.username
		or resolved.password
		or resolved.query
		or resolved.fragment
	):
		fail(f"{package} must resolve to a credential-free HTTPS archive URL")


def validate(directory: Path) -> None:
	manifest = read_json(directory, MANIFEST_NAME)
	lock = read_json(directory, LOCK_NAME)
	if manifest.get("scripts"):
		fail("the root package may not define lifecycle scripts")
	for section in ("devDependencies", "optionalDependencies", "peerDependencies", "workspaces"):
		if manifest.get(section):
			fail(f"the root package may not define {section}")
	dependencies = exact_dependencies(manifest.get("dependencies", {}), MANIFEST_NAME)
	if lock.get("lockfileVersion") != 3:
		fail("package-lock.json must use lockfileVersion 3")
	packages = lock.get("packages")
	if not isinstance(packages, dict) or not isinstance(packages.get(""), dict):
		fail("package-lock.json must contain a root packages entry")
	locked_dependencies = exact_dependencies(packages[""].get("dependencies", {}), LOCK_NAME)
	if dependencies != locked_dependencies:
		fail("package.json dependencies do not match the lock root")

	for name, version in dependencies.items():
		entry = packages.get(f"node_modules/{name}")
		if not isinstance(entry, dict) or entry.get("version") != version:
			fail(f"direct dependency {name!r} is not locked to {version}")

	for package, entry in packages.items():
		if package == "":
			continue
		if not isinstance(entry, dict) or entry.get("link") is True:
			fail(f"{package} must be an archived package")
		locked_version = entry.get("version")
		if not isinstance(locked_version, str) or not EXACT_VERSION.fullmatch(locked_version):
			fail(f"{package} must have one exact semantic version")
		validate_resolved(package, entry.get("resolved"))
		validate_integrity(package, entry.get("integrity"))


def main(argv: list[str]) -> int:
	if len(argv) != 2:
		print(f"usage: {argv[0]} LOCK_DIRECTORY", file=sys.stderr)
		return 2
	validate(lock_directory(argv[1]))
	return 0


if __name__ == "__main__":
	raise SystemExit(main(sys.argv))
