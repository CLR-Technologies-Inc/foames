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
