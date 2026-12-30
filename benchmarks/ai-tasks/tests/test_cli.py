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

"""The command line: one command runs a task, one validates tasks with the mock adapter."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests import helpers


def cli(*args, cwd=None):
	return subprocess.run(
		[sys.executable, "-m", "foames_ai_tasks", *args],
		cwd=cwd or helpers.SUITE,
		capture_output=True,
		text=True,
		timeout=600,
	)


class Cli(unittest.TestCase):
	def test_list(self):
		p = cli("list")
		self.assertEqual(p.returncode, 0, p.stderr)
		self.assertEqual(p.stdout.splitlines()[-1], "52 tasks")

	def test_run_then_report(self):
		with tempfile.TemporaryDirectory() as tmp:
			run = Path(tmp) / "run"
			p = cli("run", "fill-mask", "--adapter", "mock:oracle", "--out", str(run), "--limit", "5")
			self.assertEqual(p.returncode, 0, p.stderr)
			result = json.loads((run / "result.json").read_text())
			self.assertEqual(result["task"]["id"], "fill-mask")
			p = cli(
				"report",
				str(run / "result.json"),
				"--out",
				str(Path(tmp) / "report"),
				"--include-unpublishable",
			)
			self.assertEqual(p.returncode, 0, p.stderr)

	def test_validate_one_task(self):
		p = cli("validate", "text-classification")
		self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
		self.assertIn("1 of 1 tasks valid", p.stdout)


if __name__ == "__main__":
	unittest.main()
