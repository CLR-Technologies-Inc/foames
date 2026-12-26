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

"""The runner, the adapter interface, failure accounting and the report."""

import json
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from foames_ai_tasks import report as R
from foames_ai_tasks import runner
from foames_ai_tasks.task import NOTICE

from tests import helpers

TASK = "text-classification"
LIMIT = 12


def _scores(result):
	return json.dumps(result["scores"], sort_keys=True)


class RunnerTests(unittest.TestCase):
	def setUp(self):
		self._tmp = tempfile.TemporaryDirectory()
		self.tmp = Path(self._tmp.name)

	def tearDown(self):
		self._tmp.cleanup()

	def run_task(self, adapter, name, **kw):
		return runner.run_task(
			kw.pop("task", TASK), adapter, self.tmp / name, limit=kw.pop("limit", LIMIT), **kw
		)

	def test_same_predictions_give_same_scores(self):
		first = self.run_task("mock:baseline", "a", seed=3)
		second = self.run_task("mock:baseline", "b", seed=3)
		self.assertEqual(_scores(first), _scores(second))
		rescored = runner.score_run(self.tmp / "a")
		self.assertEqual(_scores(first), _scores(rescored))

	def test_result_records_every_required_field(self):
		r = self.run_task("mock:oracle", "oracle")
		self.assertEqual(r["task"]["id"], TASK)
		for key in ("version",):
			self.assertIn(key, r["task"])
		for key in ("sha256", "license", "split", "items", "source"):
			self.assertIn(key, r["dataset"])
		for key in ("name", "revision"):
			self.assertIn(key, r["model"])
		self.assertIn("version", r["adapter"])
		for key in (
			"settings",
			"seed",
			"hardware",
			"latency_ms",
			"peak_memory_mb",
			"cost_usd",
			"failures",
			"date",
			"baseline",
			"notice",
		):
			self.assertIn(key, r)
		self.assertIn("ci95", r["scores"]["primary"])
		self.assertTrue(all("ci95" in s for s in r["scores"]["secondary"]))
		self.assertIn("p95", r["latency_ms"])
		self.assertEqual(r["notice"], NOTICE)
		self.assertEqual(r["scores"]["primary"]["value"], 1.0)
		self.assertFalse(r["publishable"])  # the mock adapter is never a published model

	def test_failed_refused_and_malformed_items_are_counted_not_dropped(self):
		for mode in ("error", "refuse", "malformed"):
			with self.subTest(mode=mode):
				r = self.run_task(f"mock:{mode}", mode)
				f = r["failures"]
				self.assertEqual(f["count"], LIMIT)
				self.assertEqual(
					f[{"error": "error", "refuse": "refused", "malformed": "malformed"}[mode]], LIMIT
				)
				self.assertEqual(r["dataset"]["items"], LIMIT)
				self.assertEqual(r["scores"]["primary"]["value"], 0.0)

	def test_subprocess_adapter(self):
		script = self.tmp / "first_label.py"
		script.write_text(
			textwrap.dedent(
				"""
                import json, sys
                for line in sys.stdin:
                    req = json.loads(line)
                    if req["type"] == "hello":
                        out = {"name": "first-label", "revision": "r1", "adapter_version": "0.1"}
                    elif req["type"] == "predict":
                        out = {"output": {"label": req["input"]["labels"][0]}}
                    else:
                        out = {}
                    print(json.dumps(out), flush=True)
                    if req["type"] == "close":
                        break
                """
			)
		)
		r = self.run_task(f"cmd:{sys.executable} {script}", "cmd")
		self.assertEqual((r["model"]["name"], r["model"]["revision"]), ("first-label", "r1"))
		self.assertEqual(r["failures"]["count"], 0)
		self.assertIsNotNone(r["scores"]["primary"]["value"])

	def test_in_process_adapter(self):
		mod = self.tmp / "echo_adapter.py"
		mod.write_text(
			textwrap.dedent(
				"""
                from foames_ai_tasks.adapters import Adapter

                class LastLabel(Adapter):
                    def hello(self, request):
                        return {"name": "last-label", "revision": "r2", "adapter_version": "0.1"}

                    def predict(self, request):
                        return {"output": {"label": request["input"]["labels"][-1]}}
                """
			)
		)
		r = self.run_task(f"py:{mod}:LastLabel", "py")
		self.assertEqual(r["model"]["name"], "last-label")
		self.assertEqual(r["failures"]["count"], 0)

	def test_episodic_task(self):
		r = self.run_task("mock:oracle", "robot", task="robotics", limit=2)
		self.assertEqual(r["scores"]["primary"]["metric"], "success_rate")
		self.assertEqual(r["scores"]["primary"]["value"], 1.0)

	def test_report_keeps_tasks_apart_and_skips_unpublishable_runs(self):
		self.run_task("mock:oracle", "oracle")
		result = self.tmp / "oracle" / "result.json"
		text, _ = R.build([result])
		self.assertIn(NOTICE, text)
		self.assertNotIn(TASK + " |", text)  # mock runs stay out of the published report
		text, _ = R.build([result], include_unpublishable=True)
		self.assertIn(TASK, text)
		self.assertIn("baseline", text.lower())
		self.assertNotIn("overall", text.lower())


if __name__ == "__main__":
	unittest.main()
