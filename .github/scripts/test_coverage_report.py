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

"""Tests for coverage_report.py: project and patch coverage from a Cobertura file and a diff.

Run from the repository root:

    python -m unittest discover -s .github/scripts -p "test_*.py" -v
"""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import coverage_report

XML = """<?xml version="1.0" ?>
<coverage version="7.0" line-rate="0.6">
	<sources><source>/home/runner/frappe-bench/apps/foames</source></sources>
	<packages><package name="foames.foames_mes"><classes>
		<class name="oee.py" filename="foames/foames_mes/oee.py" line-rate="0.75">
			<lines>
				<line number="1" hits="1"/>
				<line number="2" hits="1"/>
				<line number="5" hits="0"/>
				<line number="6" hits="3"/>
			</lines>
		</class>
		<class name="test_oee.py" filename="foames/foames_mes/test_oee.py" line-rate="1">
			<lines><line number="1" hits="1"/></lines>
		</class>
		<class name="tests_helpers.py" filename="foames/tests_helpers.py" line-rate="1">
			<lines><line number="1" hits="1"/></lines>
		</class>
		<class name="spc.py" filename="foames/foames_mes/spc.py" line-rate="0">
			<lines><line number="10" hits="0"/></lines>
		</class>
	</classes></package></packages>
</coverage>
"""

DIFF = """diff --git a/foames/foames_mes/oee.py b/foames/foames_mes/oee.py
--- a/foames/foames_mes/oee.py
+++ b/foames/foames_mes/oee.py
@@ -4,0 +5,3 @@ def availability():
+\tif not planned:
+\t\treturn 0
+\t# a comment line
diff --git a/docs/oee.md b/docs/oee.md
--- a/docs/oee.md
+++ b/docs/oee.md
@@ -1 +1 @@
-old
+new
diff --git a/foames/gone.py b/foames/gone.py
--- a/foames/gone.py
+++ /dev/null
@@ -1,2 +0,0 @@
-x = 1
-y = 2
"""


class CoverageReportTest(unittest.TestCase):
	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self.tmp.cleanup)
		self.xml = Path(self.tmp.name) / "coverage.xml"
		self.xml.write_text(XML, encoding="utf-8")

	def test_read_coverage(self):
		files = coverage_report.read_coverage(self.xml)
		self.assertEqual(files["foames/foames_mes/oee.py"].covered, 3)
		self.assertEqual(files["foames/foames_mes/oee.py"].measured, 4)
		self.assertEqual(files["foames/foames_mes/spc.py"].covered, 0)
		# Test modules and test helpers are left out.
		self.assertEqual(sorted(files), ["foames/foames_mes/oee.py", "foames/foames_mes/spc.py"])

	def test_changed_lines(self):
		changed = coverage_report.changed_lines(DIFF)
		self.assertEqual(changed, {"foames/foames_mes/oee.py": {5, 6, 7}, "docs/oee.md": {1}})

	def test_project_only(self):
		report, notice = coverage_report.build_report(coverage_report.read_coverage(self.xml), None)
		self.assertIn("| Project | 3 | 5 | 60.00% |", report)
		self.assertNotIn("Patch", report)
		self.assertEqual(notice, "Coverage: project 60.00%")

	def test_patch_counts_only_measured_changed_lines(self):
		files = coverage_report.read_coverage(self.xml)
		report, notice = coverage_report.build_report(files, coverage_report.changed_lines(DIFF))
		# Lines 5 and 6 are statements (5 missed, 6 run); line 7 is a comment and docs/ is not measured.
		self.assertIn("| Patch (changed lines) | 1 | 2 | 50.00% |", report)
		self.assertIn("| `foames/foames_mes/oee.py` | 1/2 | 50.00% | 5 |", report)
		self.assertEqual(notice, "Coverage: project 60.00%, patch 50.00% of 2 changed lines")

	def test_patch_with_no_measured_lines(self):
		files = coverage_report.read_coverage(self.xml)
		report, notice = coverage_report.build_report(files, {"docs/oee.md": {1}})
		self.assertIn("| Patch (changed lines) | 0 | 0 | n/a |", report)
		self.assertTrue(notice.endswith("patch n/a of 0 changed lines"))

	def test_least_covered_first(self):
		report, _ = coverage_report.build_report(coverage_report.read_coverage(self.xml), None)
		self.assertLess(report.index("foames/foames_mes/spc.py"), report.index("foames/foames_mes/oee.py"))

	def test_main_writes_summary_and_notice(self):
		summary = Path(self.tmp.name) / "summary.md"
		out = io.StringIO()
		old = sys.stdin
		sys.stdin = io.StringIO(DIFF)
		try:
			with redirect_stdout(out):
				code = coverage_report.main([str(self.xml), "--diff", "--summary", str(summary)])
		finally:
			sys.stdin = old
		self.assertEqual(code, 0)
		self.assertIn("## Test coverage", summary.read_text(encoding="utf-8"))
		self.assertIn("::notice title=Coverage::Coverage: project 60.00%, patch 50.00%", out.getvalue())

	def test_missing_file_warns(self):
		out = io.StringIO()
		with redirect_stdout(out):
			code = coverage_report.main([str(Path(self.tmp.name) / "missing.xml")])
		self.assertEqual(code, 1)
		self.assertIn("::warning::No coverage report", out.getvalue())


if __name__ == "__main__":
	unittest.main()
