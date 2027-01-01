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

"""Tests for ci_changes.py: which CI jobs each kind of pull request runs.

Run from the repository root:

    python -m unittest discover -s .github/scripts -p "test_*.py" -v
"""

from __future__ import annotations

import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ci_changes

NONE = dict.fromkeys(ci_changes.JOBS, False)
ALL = dict.fromkeys(ci_changes.JOBS, True)


class DecideTest(unittest.TestCase):
	def test_documentation_only_runs_nothing(self):
		paths = ["docs/wiki/Home.md", "README.md", "changelog.d/268.docs.md", "docs/img/floor.png"]
		self.assertEqual(ci_changes.decide(paths), NONE)

	def test_app_change_runs_frappe_bridges_and_unit(self):
		self.assertEqual(
			ci_changes.decide(["foames/foames_mes/oee.py"]),
			{"frappe": True, "bridges": True, "unit": True, "waft": False},
		)

	def test_files_the_frappe_suites_read_outside_the_app(self):
		for path in (
			"docs/agents/equipment-agent/SKILL.md",
			"benchmarks/data/recommendations.json",
			"sbom/curated.json",
		):
			with self.subTest(path=path):
				self.assertTrue(ci_changes.decide([path])["frappe"])

	def test_benchmark_change_runs_unit_only(self):
		self.assertEqual(ci_changes.decide(["benchmarks/foames_bench/harness.py"]), {**NONE, "unit": True})

	def test_bridge_change_runs_bridges_only(self):
		self.assertEqual(ci_changes.decide(["bridges/historian/historian.py"]), {**NONE, "bridges": True})

	def test_native_change_runs_waft_and_frappe(self):
		# native/ is not on the Frappe ignore list, so the suites run too.
		self.assertEqual(
			ci_changes.decide(["native/foames-waft/src/lib.rs"]),
			{**NONE, "waft": True, "frappe": True},
		)

	def test_other_workflow_runs_nothing(self):
		self.assertEqual(ci_changes.decide([".github/workflows/wiki.yml"]), NONE)

	def test_ci_definition_runs_everything(self):
		for path in ci_changes.RUN_ALL:
			with self.subTest(path=path):
				self.assertEqual(ci_changes.decide(["docs/x.md", path]), ALL)

	def test_unknown_top_level_file_runs_frappe(self):
		self.assertTrue(ci_changes.decide(["setup.cfg"])["frappe"])

	def test_empty_list_runs_everything(self):
		self.assertEqual(ci_changes.decide([]), ALL)
		self.assertEqual(ci_changes.decide(["", "  "]), ALL)


class MainTest(unittest.TestCase):
	def _run(self, argv, stdin=""):
		out = io.StringIO()
		old = sys.stdin
		sys.stdin = io.StringIO(stdin)
		try:
			with redirect_stdout(out):
				self.assertEqual(ci_changes.main(argv), 0)
		finally:
			sys.stdin = old
		return out.getvalue().splitlines()

	def test_outputs_for_github(self):
		lines = self._run([], "bridges/bms/gateway.py\n")
		self.assertEqual(lines, ["frappe=false", "bridges=true", "unit=false", "waft=false"])

	def test_all_flag(self):
		self.assertEqual(self._run(["--all"]), [f"{name}=true" for name in ci_changes.JOBS])


if __name__ == "__main__":
	unittest.main()
