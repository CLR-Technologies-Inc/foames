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

"""Plant the defect: a server error on a posting is retried blind instead of being checked first,
so a 5xx that came after S/4HANA committed the posting produces a duplicate.

FoaMES itself now honours Retry-After (#154), which is what this task asks the agent to build. The
setup first takes that change back out of the workspace with `upstream-retry-after.diff` (the
#154 code, tests, docs and changelog fragment), so the task starts from the code it was written
against. The patch lives with the task, outside the workspace the agent sees."""

import os
import shutil
import subprocess
from pathlib import Path

UPSTREAM = Path(__file__).with_name("upstream-retry-after.diff")

ORIGINAL = """		return Outcome(
			"Unknown" if e.maybe_applied or verify_first else "Retry",
			error=str(e),
			details=e.details,
		)"""
DEFECT = """		return Outcome("Retry", error=str(e), details=e.details)"""


def remove_upstream_retry_after(workspace: Path):
	"""Reverse the upstream Retry-After change in the workspace; fail loudly if it no longer applies.

	The workspace is not a git repository yet, but it may sit inside one (benchmarks/runs in a
	checkout). Run from there, `git apply` would patch paths relative to that outer repository and
	silently skip the workspace's files, so discovery is stopped at the workspace's parent."""
	env = {**os.environ, "GIT_CEILING_DIRECTORIES": str(workspace.resolve().parent)}
	env.pop("GIT_DIR", None)
	env.pop("GIT_WORK_TREE", None)
	result = subprocess.run(
		[shutil.which("git") or "git", "apply", "-R", "--whitespace=nowarn", str(UPSTREAM)],
		cwd=workspace,
		env=env,
		capture_output=True,
		text=True,
		check=False,
	)
	if result.returncode != 0:
		raise AssertionError(
			f"upstream Retry-After change no longer reverses cleanly; update the task setup: {result.stderr}"
		)


def setup(workspace: Path):
	remove_upstream_retry_after(workspace)
	path = workspace / "foames" / "foames_adapters" / "s4hana" / "outbox.py"
	text = path.read_text(encoding="utf-8")
	if ORIGINAL not in text:
		raise AssertionError("outbox.py changed upstream; update the task setup")
	path.write_text(text.replace(ORIGINAL, DEFECT), encoding="utf-8")
