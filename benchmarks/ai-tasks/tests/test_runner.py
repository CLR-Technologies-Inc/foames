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

	def test_in_process_adapter_exception_is_an_item_error(self):
		mod = self.tmp / "flaky_adapter.py"
		mod.write_text(
			textwrap.dedent(
				"""
                class Flaky:
                    calls = 0

                    def hello(self, request):
                        return {"name": "flaky", "revision": "r3", "adapter_version": "0.1"}

                    def predict(self, request):
                        Flaky.calls += 1
                        if Flaky.calls % 2:
                            raise ValueError("model server dropped the request")
                        return {"output": {"label": request["input"]["labels"][0]}}

                    def close(self):
                        return {}
                """
			)
		)
		r = self.run_task(f"py:{mod}:Flaky", "flaky")
		self.assertEqual(r["dataset"]["items"], LIMIT)
		self.assertEqual(r["failures"]["error"], LIMIT // 2)
		rows = [json.loads(x) for x in (self.tmp / "flaky" / "predictions.jsonl").read_text().splitlines()]
		self.assertIn("ValueError: model server dropped the request", {row["error"] for row in rows})

	def test_custom_voice_run_records_its_own_hash_and_can_be_published(self):
		tts = self.tmp / "tts.py"
		tts.write_text(
			textwrap.dedent(
				"""
                import math, struct, sys, wave
                text = open(sys.argv[1], encoding="utf-8").read()
                with wave.open(sys.argv[2], "wb") as w:
                    w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
                    n = 80 * max(1, len(text))
                    w.writeframes(b"".join(
                        struct.pack("<h", int(8000 * math.sin(i / 3))) for i in range(n)))
                """
			)
		)
		mod = self.tmp / "silent_asr.py"
		mod.write_text(
			textwrap.dedent(
				"""
                class SilentAsr:
                    def hello(self, request):
                        return {"name": "silent-asr", "revision": "r4", "adapter_version": "0.1"}

                    def predict(self, request):
                        return {"output": {"text": ""}}
                """
			)
		)
		data = self.tmp / "data"
		with helpers.env(FOAMES_AI_TASKS_DATA=str(data)):
			voice = f"cmd:{sys.executable} {tts} {{text}} {{wav}}"
			r = runner.run_task(
				"automatic-speech-recognition", f"py:{mod}:SilentAsr", self.tmp / "voice", voice=voice
			)
			self.assertIsNone(r["dataset"]["manifest_sha256_match"])
			self.assertTrue(r["dataset"]["generator_sha256"])
			self.assertTrue(r["publishable"], r.get("unpublishable_reasons"))
			# a second voice that reads the same once cleaned gets a folder of its own
			from foames_ai_tasks import dataset as D
			from foames_ai_tasks import task as T

			asr = T.load("automatic-speech-recognition")
			self.assertNotEqual(D.dataset_root(asr, voice), D.dataset_root(asr, voice.replace(" ", "\t")))

	def test_rescoring_reuses_saved_baseline_judge_answers(self):
		from foames_ai_tasks import adapters as A

		self.run_task("mock:oracle", "judged", task="text-to-speech", limit=4)
		rows = [
			json.loads(x)
			for x in (self.tmp / "judged" / "baseline-predictions.jsonl").read_text().splitlines()
		]
		self.assertTrue(all("judges" in row for row in rows if row["status"] == "ok"))
		first = json.loads((self.tmp / "judged" / "result.json").read_text())
		opened = []
		real = A.open_adapter
		A.open_adapter = lambda spec, **kw: opened.append(spec) or real(spec, **kw)
		try:
			again = runner.score_run(self.tmp / "judged")
		finally:
			A.open_adapter = real
		self.assertEqual(opened, [])  # no judge is called again
		self.assertEqual(_scores(first), _scores(again))

	def test_rescoring_keeps_the_dataset_a_run_used(self):
		from foames_ai_tasks import dataset as D

		self.run_task("mock:baseline", "kept")
		first = json.loads((self.tmp / "kept" / "result.json").read_text())
		from foames_ai_tasks import task as T

		stamp = D.dataset_root(T.load(TASK)) / "dataset.json"
		before = stamp.stat().st_mtime_ns
		real = D.generator_fingerprint
		D.generator_fingerprint = lambda task: "code changed since the run"
		try:
			again = runner.score_run(self.tmp / "kept")  # must not regenerate the cached dataset
		finally:
			D.generator_fingerprint = real
		self.assertEqual(_scores(first), _scores(again))
		self.assertEqual(stamp.stat().st_mtime_ns, before)

	def test_windows_command_lines_keep_backslashes(self):
		import os

		from foames_ai_tasks import adapters as A

		real = os.name
		os.name = "nt"
		try:
			argv = A.split_command(r'C:\Python\python.exe "C:\My Tools\tts.py" {text} {wav}')
		finally:
			os.name = real
		self.assertEqual(argv, [r"C:\Python\python.exe", r"C:\My Tools\tts.py", "{text}", "{wav}"])
		self.assertEqual(
			A._split_windows(r'tts --voice="en-us" --model="C:\My Models\m" a\\"b c"'),
			["tts", "--voice=en-us", r"--model=C:\My Models\m", r"a\b c"],
		)

	def test_unjudged_run_still_names_the_mock_judge(self):
		mod = self.tmp / "no_audio.py"
		mod.write_text(
			textwrap.dedent(
				"""
                class NoAudio:
                    def hello(self, request):
                        return {"name": "no-audio", "revision": "r5", "adapter_version": "0.1"}

                    def predict(self, request):
                        return {"error": "no speech engine"}
                """
			)
		)
		r = runner.run_task("text-to-speech", f"py:{mod}:NoAudio", self.tmp / "tts")
		self.assertFalse(r["publishable"])
		self.assertTrue(any("judge is the mock adapter" in x for x in r["unpublishable_reasons"]))

	def test_output_naming_another_items_file_is_malformed(self):
		mod = self.tmp / "borrower.py"
		mod.write_text(
			textwrap.dedent(
				"""
                import pathlib

                class Borrower:
                    first = None

                    def hello(self, request):
                        return {"name": "borrower", "revision": "r6", "adapter_version": "0.1"}

                    def predict(self, request):
                        out = pathlib.Path(request["output_dir"])
                        if Borrower.first is None:
                            Borrower.first = out / "image.png"
                            Borrower.first.write_bytes(b"not used")
                        return {"output": {"image": str(Borrower.first)}}
                """
			)
		)
		self.run_task(f"py:{mod}:Borrower", "borrow", task="image-text-to-image", limit=3)
		rows = [json.loads(x) for x in (self.tmp / "borrow" / "predictions.jsonl").read_text().splitlines()]
		self.assertEqual([r["status"] for r in rows[1:]], ["malformed", "malformed"])
		self.assertIn("outside this item's output folder", rows[1]["error"])

	def test_failed_calls_count_in_latency(self):
		mod = self.tmp / "slow_fail.py"
		mod.write_text(
			textwrap.dedent(
				"""
                class AlwaysFails:
                    def hello(self, request):
                        return {"name": "fails", "revision": "r7", "adapter_version": "0.1"}

                    def predict(self, request):
                        raise TimeoutError("no answer")
                """
			)
		)
		r = self.run_task(f"py:{mod}:AlwaysFails", "fails", limit=4)
		self.assertEqual(r["latency_ms"]["calls"], 4)
		run = json.loads((self.tmp / "fails" / "run.json").read_text())
		self.assertEqual(len(run["latencies_ms"]), 4)

	def test_peak_memory_held_by_an_earlier_child_is_not_the_adapters(self):
		real = runner._children_peak_mb
		runner._children_peak_mb = lambda: 900.0
		try:
			memory = runner._peak_memory(False, {}, children_before=900.0)
		finally:
			runner._children_peak_mb = real
		self.assertIsNone(memory["value"])
		self.assertIn("not separable", memory["method"])

	def test_judge_that_cannot_start_keeps_predictions(self):
		r = runner.run_task(
			"text-to-speech",
			"mock:oracle",
			self.tmp / "nojudge",
			limit=2,
			judges={"asr": "cmd:" + str(self.tmp / "no-such-judge")},
		)
		self.assertTrue((self.tmp / "nojudge" / "predictions.jsonl").is_file())
		self.assertIn("asr judge failed to start", r["unpublishable_reasons"])
		self.assertEqual(r["judges"]["asr"]["name"], "failed to start")

	def test_judge_request_carries_the_protocol_fields(self):
		from foames_ai_tasks import adapters as A

		seen = []
		real = A.open_adapter

		def spy(spec, *args, **kw):
			adapter = real(spec, *args, **kw)
			predict = adapter.predict
			adapter.predict = lambda req: seen.append(req) or predict(req)
			return adapter

		A.open_adapter = spy
		try:
			self.run_task("mock:oracle", "judged2", task="text-to-speech", limit=1)
		finally:
			A.open_adapter = real
		judge_calls = [req for req in seen if req["task"] == "automatic-speech-recognition"]
		self.assertTrue(judge_calls)
		for key in ("task_version", "input_schema", "output_schema", "output_dir"):
			self.assertIn(key, judge_calls[0])

	def test_report_gives_each_dataset_its_own_table(self):
		self.run_task("mock:oracle", "one")
		path = self.tmp / "one" / "result.json"
		other = json.loads(path.read_text())
		other["dataset"]["sha256"] = "f" * 64
		other["model"]["name"] = "other-voice"
		(self.tmp / "two").mkdir()
		(self.tmp / "two" / "result.json").write_text(json.dumps(other))
		text, summary = R.build([path, self.tmp / "two" / "result.json"], include_unpublishable=True)
		self.assertEqual(text.count(f"## {TASK} "), 2)
		self.assertEqual(len({row["dataset_sha256"] for row in summary["tasks"][TASK]}), 2)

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
