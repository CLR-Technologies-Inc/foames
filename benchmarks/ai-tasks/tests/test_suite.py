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

"""Suite-wide rules: 52 complete task folders, the original scenario list, standard-library-only
code, and no link from foames to the suite."""

import ast
import sys
import unittest

from foames_ai_tasks import task as T

from tests import helpers

FAMILY_COUNTS = {
	"text": 12,
	"mixed-input": 9,
	"vision-video-3d": 19,
	"audio": 6,
	"tables-forecasting": 3,
	"robotics-learning": 2,
	"graph": 1,
}


class SuiteRules(unittest.TestCase):
	def test_52_complete_tasks(self):
		ids = T.list_ids()
		self.assertEqual(len(ids), 52)
		families = {}
		for tid in ids:
			with self.subTest(task=tid):
				task = T.load(tid)
				self.assertEqual(T.check_task(task), [])
				families[task.spec["family"]] = families.get(task.spec["family"], 0) + 1
				readme = (task.folder / "README.md").read_text(encoding="utf-8")
				self.assertIn(T.NOTICE, readme)
				self.assertIn("## Changes from the original scenario", readme)
				lic = task.manifest["license"]
				self.assertTrue(lic.get("spdx") and lic.get("redistribution") == "allowed")
		self.assertEqual(families, FAMILY_COUNTS)

	def test_standard_library_only(self):
		"""The suite and every task import only the standard library and the suite itself."""
		allowed = set(sys.stdlib_module_names) | {"foames_ai_tasks", "tests", "__future__"}
		files = sorted((helpers.SUITE / "foames_ai_tasks").glob("*.py")) + sorted(
			(helpers.SUITE / "tasks").glob("*/*.py")
		)
		for path in files:
			tree = ast.parse(path.read_text(encoding="utf-8"))
			for node in ast.walk(tree):
				names = []
				if isinstance(node, ast.Import):
					names = [a.name for a in node.names]
				elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
					names = [node.module]
				for name in names:
					with self.subTest(file=str(path.relative_to(helpers.SUITE)), module=name):
						self.assertIn(name.split(".")[0], allowed)

	def test_foames_does_not_import_the_suite(self):
		"""Installing and running foames needs nothing from this suite."""
		app = helpers.SUITE.parents[1] / "foames"
		if not app.is_dir():
			self.skipTest("foames package not in this checkout")
		offenders = [
			str(p.relative_to(app))
			for p in app.rglob("*.py")
			if "foames_ai_tasks" in p.read_text(encoding="utf-8", errors="replace")
		]
		self.assertEqual(offenders, [])


if __name__ == "__main__":
	unittest.main()
