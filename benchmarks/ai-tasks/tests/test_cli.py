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
