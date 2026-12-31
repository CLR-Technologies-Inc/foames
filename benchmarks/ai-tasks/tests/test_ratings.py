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

"""Loading rating sheets and turning them into a rated primary score."""

import csv
import tempfile
import unittest
from pathlib import Path

from foames_ai_tasks import ratings as RT
from foames_ai_tasks import runner
from foames_ai_tasks import task as T

from tests import helpers

TASK = "text-generation"


class RatingTests(unittest.TestCase):
	def setUp(self):
		self._tmp = tempfile.TemporaryDirectory()
		self.tmp = Path(self._tmp.name)
		self.task = T.load(TASK)
		self.run = self.tmp / "run"
		runner.run_task(TASK, "mock:oracle", self.run, limit=3)
		self.packet = self.tmp / "packet"
		RT.make_packet(self.task, [self.run], self.packet, seed=5)
		self.crits = [c["id"] for c in RT.load_rubric(self.task)["criteria"]]
		with (self.packet / "ratings-template.csv").open(encoding="utf-8") as fh:
			self.blind = [row["blind_id"] for row in csv.DictReader(fh)]

	def tearDown(self):
		self._tmp.cleanup()

	def sheet(self, name, rater, rows=None, encoding="utf-8"):
		path = self.tmp / name
		with path.open("w", newline="", encoding=encoding) as fh:
			w = csv.writer(fh)
			w.writerow(["blind_id", "rater_id", "rater_type", *self.crits])
			for blind in rows or self.blind:
				w.writerow([blind, rater, "human", *[3] * len(self.crits)])
		return path

	def test_sheet_saved_with_a_byte_order_mark_is_read(self):
		path = self.sheet("bom.csv", "r1", encoding="utf-8-sig")
		loaded = RT.load_ratings(self.task, self.run, [path])
		self.assertEqual(sum(len(v) for v in loaded.values()), len(self.blind))

	def test_a_rater_counts_once_per_item(self):
		first = self.sheet("a.csv", "r1")
		again = self.sheet("b.csv", "r1")
		with self.assertRaises(RT.RatingError):
			RT.load_ratings(self.task, self.run, [first, again])

	def test_all_failed_rated_run_is_not_reported_as_human_rated(self):
		items = [object()] * 3
		rated = RT.primary_from_ratings(self.task, items, [None, None, None], {})
		self.assertEqual(rated["source"], "automatic")
		self.assertEqual(rated["extra"], {"raters": 0})
		self.assertEqual(rated["value"], float(RT.load_rubric(self.task)["scale"]["min"]))

	def test_refused_rated_run_scores_the_minimum_without_raters(self):
		r = runner.run_task(TASK, "mock:refuse", self.tmp / "refused", limit=3)
		primary = r["scores"]["primary"]
		self.assertEqual(primary["source"], "automatic")
		self.assertEqual(primary["ci95"][0], primary["ci95"][1])
		self.assertEqual(r["failures"]["refused"], 3)


if __name__ == "__main__":
	unittest.main()
