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

"""Summarise a Cobertura coverage.xml for a CI run, for the whole app and for changed lines.

ci.yml runs this after the Frappe v16 + ERPNext suite, which runs with `--coverage`. It reports
two numbers, the way hosted coverage services do:

- project coverage: covered lines over measurable lines in every measured file;
- patch coverage: of the lines a pull request adds or changes in measured files, how many
  the tests ran. A line that holds no statement (a comment, a blank line) does not count.

It writes a Markdown report (for $GITHUB_STEP_SUMMARY) and prints one `::notice` line, so the
numbers show on the pull request's checks. The report is information only: the script exits 0
whatever the coverage, and only fails when the coverage file itself cannot be read.

Standard library only. With `--diff`, it reads `git diff --unified=0` output on stdin:

    git diff --unified=0 HEAD^1 HEAD | python .github/scripts/coverage_report.py coverage.xml \\
        --diff --summary "$GITHUB_STEP_SUMMARY"
"""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

# Test modules and shared test helpers run in full by definition; counting them would lift
# the project number without saying anything about the app.
TEST_FILES = re.compile(r"(^|/)(tests?_[^/]*\.py|tests/.*)$")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
TOP_FILES = 15


@dataclass
class FileCoverage:
	"""Line hits of one measured file: line number -> hit count."""

	hits: dict[int, int] = field(default_factory=dict)

	@property
	def covered(self) -> int:
		return sum(1 for count in self.hits.values() if count > 0)

	@property
	def measured(self) -> int:
		return len(self.hits)


def read_coverage(path: Path) -> dict[str, FileCoverage]:
	"""Read a Cobertura XML file into {repository path: FileCoverage}."""
	root = ET.parse(path).getroot()
	files: dict[str, FileCoverage] = {}
	for cls in root.iter("class"):
		name = cls.get("filename", "")
		if TEST_FILES.search(name):
			continue
		entry = files.setdefault(name, FileCoverage())
		for line in cls.iter("line"):
			number = int(line.get("number", "0"))
			entry.hits[number] = max(entry.hits.get(number, 0), int(line.get("hits", "0")))
	return files


def changed_lines(diff: str) -> dict[str, set[int]]:
	"""Map each file in a `git diff --unified=0` to the line numbers it adds or changes."""
	changed: dict[str, set[int]] = {}
	current: str | None = None
	for line in diff.splitlines():
		if line.startswith("+++ "):
			target = line[4:].strip()
			current = target[2:] if target.startswith("b/") else None
			continue
		match = HUNK.match(line)
		if match and current:
			start, count = int(match.group(1)), int(match.group(2) or "1")
			changed.setdefault(current, set()).update(range(start, start + count))
	return changed


def resolve(files: dict[str, FileCoverage], path: str) -> FileCoverage | None:
	"""Find a repository path among the measured files, whose names may drop a leading folder."""
	if path in files:
		return files[path]
	for name, entry in files.items():
		if path.endswith("/" + name):
			return entry
	return None


def percent(covered: int, measured: int) -> str:
	return f"{100 * covered / measured:.2f}%" if measured else "n/a"


def build_report(files: dict[str, FileCoverage], changed: dict[str, set[int]] | None) -> tuple[str, str]:
	"""Return (Markdown report, one-line notice)."""
	covered = sum(f.covered for f in files.values())
	measured = sum(f.measured for f in files.values())
	lines = [
		"## Test coverage (Frappe v16 + ERPNext)",
		"",
		"Information only: coverage does not pass or fail this run.",
		"",
		"| | Covered | Measured | Coverage |",
		"|---|---:|---:|---:|",
		f"| Project | {covered} | {measured} | {percent(covered, measured)} |",
	]
	notice = f"Coverage: project {percent(covered, measured)}"
	patch_rows: list[str] = []
	if changed is not None:
		patch_covered = patch_measured = 0
		for path in sorted(changed):
			entry = resolve(files, path)
			if entry is None:
				continue
			lines_here = [n for n in changed[path] if n in entry.hits]
			if not lines_here:
				continue
			hit = [n for n in lines_here if entry.hits[n] > 0]
			missed = sorted(set(lines_here) - set(hit))
			patch_covered += len(hit)
			patch_measured += len(lines_here)
			shown = ", ".join(str(n) for n in missed[:20]) + (" ..." if len(missed) > 20 else "")
			patch_rows.append(
				f"| `{path}` | {len(hit)}/{len(lines_here)} | {percent(len(hit), len(lines_here))} | {shown} |"
			)
		lines.append(
			f"| Patch (changed lines) | {patch_covered} | {patch_measured} | "
			f"{percent(patch_covered, patch_measured)} |"
		)
		notice += f", patch {percent(patch_covered, patch_measured)} of {patch_measured} changed lines"
	if patch_rows:
		lines += [
			"",
			"### Changed files",
			"",
			"| File | Lines run | Coverage | Lines not run |",
			"|---|---:|---:|---|",
			*patch_rows,
		]
	least = sorted(
		((name, f) for name, f in files.items() if f.measured),
		key=lambda item: (item[1].covered / item[1].measured, -item[1].measured),
	)[:TOP_FILES]
	if least:
		lines += [
			"",
			f"### {len(least)} least covered files",
			"",
			"| File | Covered | Coverage |",
			"|---|---:|---:|",
		]
		lines += [
			f"| `{name}` | {f.covered}/{f.measured} | {percent(f.covered, f.measured)} |" for name, f in least
		]
	return "\n".join(lines) + "\n", notice


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
	parser.add_argument("coverage_xml", type=Path)
	parser.add_argument("--diff", action="store_true", help="read a git diff on stdin for patch coverage")
	parser.add_argument("--summary", type=Path, help="append the Markdown report to this file")
	args = parser.parse_args(argv)
	try:
		files = read_coverage(args.coverage_xml)
	except (OSError, ET.ParseError) as error:
		print(f"::warning::No coverage report: {error}")
		return 1
	changed = changed_lines(sys.stdin.read()) if args.diff else None
	report, notice = build_report(files, changed)
	if args.summary:
		with args.summary.open("a", encoding="utf-8") as out:
			out.write(report)
	else:
		print(report)
	print(f"::notice title=Coverage::{notice}")
	return 0


if __name__ == "__main__":
	sys.exit(main())
