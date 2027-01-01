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

"""Decide which CI jobs a pull request needs, from the list of files it changes.

ci.yml runs this in its `changes` job. Each job below runs when the pull request changes a
file it reads; `CI gate` then reports one result for the whole workflow. A push to main,
and any event other than a pull request, runs every job.

- `frappe`: the Frappe v15, v16 and v16 + ERPNext test suites. They run unless every changed
  file is one the suites never read (documentation, the benchmark harness, bridges, examples,
  changelog fragments, the dev bench, other workflows). The suites read `docs/agents/`,
  `benchmarks/data/recommendations.json` and `sbom/`, so those count as app files.
- `bridges`: the bridge tests, which import modules from `foames/`.
- `unit`: the benchmark harness and foaMES-smells tests, which also import from `foames/`.
- `waft`: the Rust WAFT bridge under `native/`.

A change to ci.yml, to this script or to pyproject.toml runs everything. So does an empty
or unreadable file list: when in doubt, test.

Standard library only. Reads paths, one per line, on stdin and writes `name=true|false`
lines for $GITHUB_OUTPUT on stdout:

    git diff --name-only HEAD^1 HEAD | python .github/scripts/ci_changes.py
    python .github/scripts/ci_changes.py --all   # every job, for pushes and manual runs
"""

from __future__ import annotations

import argparse
import sys
from fnmatch import fnmatchcase

JOBS = ("frappe", "bridges", "unit", "waft")

# Any of these runs every job.
RUN_ALL = (
	".github/workflows/ci.yml",
	".github/scripts/ci_changes.py",
	"pyproject.toml",
)

# Files the Frappe test suites read although they sit outside foames/.
FRAPPE_READS = (
	"docs/agents/*",
	"benchmarks/data/recommendations.json",
	"sbom/*",
)

# Files the Frappe test suites never read. Anything not listed here runs them.
FRAPPE_IGNORES = (
	"*.md",
	"docs/*",
	"benchmarks/*",
	"bridges/*",
	"smells/*",
	"examples/*",
	"changelog.d/*",
	"cla/*",
	"docker/*",
	".github/*",
	".devin/*",
	"LICENSE",
	"NOTICE",
	".deepsource.toml",
	".editorconfig",
	".eslintrc",
	".gitleaks.toml",
	".pre-commit-config.yaml",
)

# The other jobs run when a changed file matches one of their patterns.
JOB_PATHS = {
	"bridges": ("bridges/*", "foames/*"),
	"unit": ("benchmarks/*", "smells/*", "foames/*"),
	"waft": ("native/*",),
}


def _matches(path: str, patterns: tuple[str, ...]) -> bool:
	# fnmatch's `*` also matches `/`, so "docs/*" covers every file below docs/.
	return any(fnmatchcase(path, pattern) for pattern in patterns)


def _frappe_needed(path: str) -> bool:
	return _matches(path, FRAPPE_READS) or not _matches(path, FRAPPE_IGNORES)


def decide(paths: list[str]) -> dict[str, bool]:
	"""Map each job name to whether the changed `paths` need it."""
	paths = [p.strip() for p in paths if p.strip()]
	if not paths or any(p in RUN_ALL for p in paths):
		return dict.fromkeys(JOBS, True)
	needed = {name: any(_matches(p, patterns) for p in paths) for name, patterns in JOB_PATHS.items()}
	needed["frappe"] = any(_frappe_needed(p) for p in paths)
	return {name: needed[name] for name in JOBS}


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
	parser.add_argument("--all", action="store_true", help="run every job (pushes, manual runs)")
	args = parser.parse_args(argv)
	needed = dict.fromkeys(JOBS, True) if args.all else decide(sys.stdin.read().splitlines())
	for name, run in needed.items():
		print(f"{name}={'true' if run else 'false'}")
	return 0


if __name__ == "__main__":
	sys.exit(main())
