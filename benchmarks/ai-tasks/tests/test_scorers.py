"""Every scorer's known correct, incorrect and malformed predictions give their stated scores.

Each task's scorer.py carries its own examples (``examples(ctx)``); this test runs all of them,
one sub-test per task, so a failure names the task.
"""

import tempfile
import unittest
from pathlib import Path

from foames_ai_tasks import task as T
from foames_ai_tasks import validate as V

from tests import helpers


class ScorerExamples(unittest.TestCase):
	def test_every_scorer(self):
		ids = T.list_ids()
		self.assertEqual(len(ids), 52)
		with tempfile.TemporaryDirectory() as tmp:
			for tid in ids:
				with self.subTest(task=tid):
					task = T.load(tid)
					work = Path(tmp) / tid
					work.mkdir()
					self.assertEqual(V.check_examples(task, work), [])


if __name__ == "__main__":
	unittest.main()
