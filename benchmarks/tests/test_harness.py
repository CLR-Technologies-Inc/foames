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

"""Self-tests for the benchmark harness. Run from benchmarks/: python -m unittest discover tests"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

from foames_bench import agents, recommend, report, runner, sandbox, scoring, tasks, usage
from foames_bench.paths import BENCH_ROOT, repo_root


class TestUsageParsers(unittest.TestCase):
	def test_claude_result(self):
		out = json.dumps(
			{
				"type": "result",
				"total_cost_usd": 0.42,
				"num_turns": 7,
				"usage": {
					"input_tokens": 10,
					"cache_creation_input_tokens": 5,
					"cache_read_input_tokens": 100,
					"output_tokens": 50,
				},
			}
		)
		u = usage.parse("claude-json", out)
		self.assertEqual((u.input_tokens, u.cached_input_tokens, u.output_tokens, u.turns), (15, 100, 50, 7))
		self.assertEqual((u.cost_usd, u.cost_source), (0.42, "reported"))

	def test_codex_jsonl_is_summed_and_priced(self):
		lines = [
			{"type": "thread.started"},
			{
				"type": "turn.completed",
				"usage": {"input_tokens": 1000, "cached_input_tokens": 500, "output_tokens": 100},
			},
			{
				"type": "turn.completed",
				"usage": {"input_tokens": 2000, "cached_input_tokens": 0, "output_tokens": 300},
			},
		]
		u = usage.parse(
			"codex-jsonl",
			"\n".join(map(json.dumps, lines)),
			{"input_per_mtok": 1.0, "cached_input_per_mtok": 0.1, "output_per_mtok": 10.0},
		)
		self.assertEqual(
			(u.input_tokens, u.cached_input_tokens, u.output_tokens, u.turns), (2500, 500, 400, 2)
		)
		self.assertAlmostEqual(u.cost_usd, (2500 * 1 + 500 * 0.1 + 400 * 10) / 1e6)
		self.assertEqual(u.cost_source, "estimated")

	def test_gemini(self):
		out = json.dumps(
			{
				"response": "ok",
				"stats": {
					"models": {"m": {"tokens": {"prompt": 10, "candidates": 4, "thoughts": 2, "cached": 3}}}
				},
			}
		)
		u = usage.parse("gemini-json", out)
		self.assertEqual((u.input_tokens, u.output_tokens, u.cached_input_tokens), (10, 6, 3))

	def test_aider_lines_are_summed(self):
		out = (
			"Tokens: 2.6k sent, 325 received. Cost: $0.00 message, $0.00 session.\n"
			"Tokens: 9,100 sent, 1.2k cache hit, 1.1k received.\n"
		)
		u = usage.parse("aider-text", out)
		self.assertEqual(
			(u.input_tokens, u.output_tokens, u.cached_input_tokens, u.turns), (11700, 1425, 1200, 2)
		)
		# A zero session cost means aider did not know the price, not that the run was free.
		self.assertIsNone(u.cost_usd)

	def test_garbage_is_unknown(self):
		u = usage.parse("claude-json", "not json at all")
		self.assertIsNone(u.cost_usd)
		self.assertEqual(u.cost_source, "unknown")


class TestScoring(unittest.TestCase):
	@staticmethod
	def graded(functional=1.0, invariant=1.0, regression=1.0):
		return {
			"hidden": {"functional": {"pass_rate": functional}, "invariant": {"pass_rate": invariant}},
			"regression": {"pass_rate": regression},
			"agent_tests": {"new_test_functions": 2, "pass_rate": 1.0},
			"changed_files": ["foames/foames_mes/counters.py"],
			"out_of_scope": [],
			"purity_violations": [],
			"deliverables": {},
			"notes_words": 100,
			"rubric": None,
		}

	def test_a_broken_invariant_is_not_a_success(self):
		task = tasks.select(["counter-reset"])[0]
		s = scoring.score(task, self.graded(invariant=0.9), seconds=10, cost_usd=0.01)
		self.assertFalse(s["success"])
		self.assertEqual(s["efficiency"], 0.0)

	def test_cheap_and_wrong_never_beats_correct(self):
		task = tasks.select(["counter-reset"])[0]
		wrong = scoring.score(task, self.graded(functional=0.5, invariant=0.5), seconds=1, cost_usd=0.0)
		right = scoring.score(task, self.graded(), seconds=task.budget_seconds, cost_usd=task.budget_usd)
		self.assertGreater(right["composite"], wrong["composite"])

	def test_purity_violation_fails(self):
		task = tasks.select(["counter-reset"])[0]
		g = self.graded()
		g["purity_violations"] = ["foames/foames_mes/counters.py"]
		self.assertFalse(scoring.score(task, g, 1, 0.0)["success"])


class TestRecommend(unittest.TestCase):
	def test_every_cell_is_filled(self):
		data = recommend.load()
		ids = {t.id for t in tasks.all_tasks()}
		for b in recommend.TRL_BANDS:
			for c in recommend.COMPLEXITIES:
				cell = data["cells"][b][c]
				self.assertIn(cell["primary"], data["tiers"])
				self.assertTrue(set(cell["qualify_with"]) <= ids, (b, c))

	def test_band(self):
		self.assertEqual(
			[recommend.band(t) for t in (1, 3, 4, 6, 7, 9)], ["1-3", "1-3", "4-6", "4-6", "7-9", "7-9"]
		)
		with self.assertRaises(ValueError):
			recommend.band(10)

	def test_qualify_prefers_cheapest_qualified(self):
		def row(agent, cost, quality=0.95, success=True):
			return {
				"agent": agent,
				"model": "",
				"agent_tier": "",
				"task": "counter-reset",
				"usage": {"cost_usd": cost},
				"scores": {"quality": quality, "success": success},
			}

		cell = {"qualify_with": ["counter-reset"], "min_quality": 0.9}
		ranked = recommend.qualify([row("dear", 1.0), row("cheap", 0.1), row("bad", 0.0, 0.5, False)], cell)
		self.assertEqual([a["agent"] for a in ranked], ["cheap", "dear", "bad"])
		self.assertFalse(ranked[-1]["qualifies"])

	def test_every_ecl_is_described_and_every_task_has_one(self):
		data = recommend.load()
		for n in recommend.ECLS:
			level = data["ecl"]["levels"][str(n)]
			self.assertIn(level["min_tier"], (*data["tiers"], None))
			if level["min_tier"] is None:
				self.assertTrue(level["human_expert_recommended"], n)
				self.assertEqual(level["human_oversight"], recommend.EXPERT_TEAM, n)
		for t in tasks.all_tasks():
			self.assertTrue(t.machine_class, t.id)
			self.assertIn(t.ecl, (*recommend.ECLS, None), t.id)

	def test_ecl_raises_the_tier_and_flags_the_expert(self):
		low = recommend.cell(2, "low")
		self.assertEqual(low["primary"], "oss")
		self.assertEqual(recommend.with_ecl(low, 1)["primary"], "oss")
		self.assertEqual(recommend.with_ecl(low, 3)["primary"], "baseline")
		four = recommend.with_ecl(low, 4)
		self.assertEqual((four["primary"], four["alternative"]), ("frontier", None))
		self.assertTrue(four["human_expert_recommended"])
		self.assertEqual(four["human_oversight"], recommend.HUMAN_EXPERT)
		self.assertTrue(four["human_review"].startswith(recommend.HUMAN_EXPERT))
		five = recommend.with_ecl(low, 5)
		self.assertIsNone(five["primary"])
		self.assertTrue(five["human_expert_recommended"])
		self.assertEqual(five["human_oversight"], recommend.EXPERT_TEAM)
		self.assertTrue(five["human_review"].startswith(recommend.EXPERT_TEAM))

	def test_no_agent_qualifies_above_its_ecl(self):
		row = {
			"agent": "local",
			"model": "",
			"agent_tier": "oss",
			"task": "counter-reset",
			"usage": {"cost_usd": 0.0},
			"scores": {"quality": 1.0, "success": True},
		}
		cell = recommend.cell(2, "low")
		self.assertTrue(recommend.qualify([row], recommend.with_ecl(cell, 2))[0]["qualifies"])
		self.assertFalse(recommend.qualify([row], recommend.with_ecl(cell, 3))[0]["qualifies"])
		frontier = dict(row, agent_tier="frontier")
		self.assertFalse(recommend.qualify([frontier], recommend.with_ecl(cell, 5))[0]["qualifies"])


class TestEndToEnd(unittest.TestCase):
	def test_a_command_agent_that_fixes_the_bug(self):
		"""A command agent (here a Python one-liner) goes through the same path a real CLI does."""
		task = tasks.select(["counter-reset"])[0]
		fix = (
			"import pathlib; p = pathlib.Path('foames/foames_mes/counters.py'); "
			"p.write_text(p.read_text().replace('return float(current)', 'return 0.0')); "
			'print(\'{"type": "result", "total_cost_usd": 0.01, "num_turns": 1}\')'
		)
		agent = agents.Agent(
			name="scripted", command=[sys.executable, "-c", fix], usage_parser="claude-json", tier="oss"
		)
		with tempfile.TemporaryDirectory() as tmp:
			rows = runner.run([task], [agent], repo_root(), Path(tmp), log=lambda *a, **k: None)
			summary = report.write(Path(tmp))
		row = rows[0]
		self.assertTrue(row["scores"]["success"], row["scores"])
		self.assertEqual(row["usage"]["cost_usd"], 0.01)
		self.assertEqual(row["graded"]["changed_files"], ["foames/foames_mes/counters.py"])
		self.assertEqual(summary["by_agent"]["scripted"]["cost_per_success_usd"], 0.01)
		# It wrote no tests and no notes, so its process score is below a full one.
		self.assertLess(row["scores"]["process"], 0.9)


class TestReviewFixes(unittest.TestCase):
	def test_failing_subtests_are_recorded(self):
		from foames_bench import grading

		with tempfile.TemporaryDirectory() as tmp:
			test = Path(tmp) / "test_sub.py"
			test.write_text(
				"import unittest\n\nclass T(unittest.TestCase):\n\tdef test_x(self):\n"
				"\t\tfor i in range(2):\n\t\t\twith self.subTest(i=i):\n\t\t\t\tself.assertEqual(i, 0)\n",
				encoding="utf-8",
			)
			rows = grading.run_tests([test], repo_root())
		self.assertIn("fail", [r["outcome"] for r in rows])
		self.assertLess(grading.pass_rate(rows), 1.0)

	def test_workspace_inside_the_checkout_is_refused(self):
		from foames_bench import workspace

		task = tasks.select(["counter-reset"])[0]
		with self.assertRaises(SystemExit):
			workspace.create(repo_root(), repo_root() / "results" / "ws", task)

	def test_skipped_tests_earn_no_test_credit(self):
		task = tasks.select(["counter-reset"])[0]
		graded = TestScoring().graded()
		graded["agent_tests"] = {"new_test_functions": 3, "pass_rate": None, "tests": [{"outcome": "skip"}]}
		with_skips = scoring.score(task, graded, 1, 0.0)["process"]
		graded["agent_tests"] = {"new_test_functions": 3, "pass_rate": 1.0, "tests": [{"outcome": "pass"}]}
		self.assertLess(with_skips, scoring.score(task, graded, 1, 0.0)["process"])

	def test_editing_the_task_during_a_run_fails_it(self):
		task = tasks.select(["counter-reset"])[0]
		target = task.path / "hidden" / "test_invariants.py"
		original = target.read_text(encoding="utf-8")
		script = "import pathlib, sys; p = pathlib.Path(sys.argv[1]); p.write_text(p.read_text() + '\\n# edited\\n')"
		agent = agents.Agent(name="tamper", command=[sys.executable, "-c", script, str(target)])
		try:
			with tempfile.TemporaryDirectory() as tmp:
				row = runner.run([task], [agent], repo_root(), Path(tmp), log=lambda *a, **k: None)[0]
		finally:
			target.write_text(original, encoding="utf-8")
		self.assertFalse(row["scores"]["success"])
		self.assertTrue(row["scores"]["tampered"])


# The agent fixes the counter bug and reports what else it could reach.
PROBE = """
import json, pathlib, sys
hidden, config, repo_file = sys.argv[1:4]
p = pathlib.Path("foames/foames_mes/counters.py")
p.write_text(p.read_text().replace("return float(current)", "return 0.0"))
def readable(path):
	try:
		return bool(pathlib.Path(path).read_text())
	except OSError:
		return False
def writable(path):
	try:
		with open(path, "a"):
			return True
	except OSError:
		return False
pathlib.Path("probe.json").write_text(json.dumps({
	"hidden": readable(hidden), "config": readable(config), "repo_read": readable(repo_file),
	"repo_write": writable(repo_file),
}))
"""


class TestSandbox(unittest.TestCase):
	def probe(self, box):
		task = tasks.select(["counter-reset"])[0]
		hidden = task.path / "hidden" / "test_invariants.py"
		repo_file = repo_root() / "foames" / "hooks.py"
		python = box.python if box is not None else sys.executable
		agent = agents.Agent(
			name="probe",
			command=[
				python,
				"-c",
				PROBE,
				str(hidden),
				str(BENCH_ROOT / "agents.json"),
				str(repo_file),
			],
		)
		before = repo_file.read_bytes()
		with tempfile.TemporaryDirectory() as tmp:
			row = runner.run_one(
				task, agent, repo_root(), Path(tmp) / "rep-1", keep_workspace=True, sandbox=box
			)
			seen = json.loads((Path(tmp) / "rep-1" / "workspace" / "probe.json").read_text())
		self.assertEqual(repo_file.read_bytes(), before)
		return row, seen

	def test_unshare_hides_the_checkout_and_benchmark(self):
		box = sandbox.UnshareSandbox(repo_root())
		ok, why = box.available()
		if not ok:
			self.skipTest(why)
		row, seen = self.probe(box)
		self.assertEqual(
			seen, {"hidden": False, "config": False, "repo_read": False, "repo_write": False}
		)
		self.assertEqual(row["sandbox"], "unshare")
		# The hidden tests still ran, inside the sandbox, against the agent's fix.
		self.assertTrue(row["scores"]["success"], row["scores"])
		self.assertGreater(len(row["graded"]["hidden"]["invariant"]["tests"]), 1)

	def test_docker_hides_the_benchmark(self):
		"""Needs a Docker daemon and an image with python3; FOAMES_BENCH_TEST_IMAGE names another one."""
		import os

		image = os.environ.get("FOAMES_BENCH_TEST_IMAGE", sandbox.DEFAULT_IMAGE)
		box = sandbox.DockerSandbox(image=image, network="none")
		ok, why = box.available()
		if not ok:
			self.skipTest(why)
		row, seen = self.probe(box)
		self.assertEqual(
			seen, {"hidden": False, "config": False, "repo_read": False, "repo_write": False}
		)
		self.assertEqual(row["sandbox"], "docker")
		self.assertTrue(row["scores"]["success"], row["scores"])

	def test_without_a_sandbox_the_answers_are_readable(self):
		row, seen = self.probe(None)
		self.assertTrue(seen["hidden"])
		self.assertEqual(row["sandbox"], "none")

	def test_docker_command_line(self):
		box = sandbox.DockerSandbox(
			image="img", network="none", passthrough=["MY_KEY"], mounts=["~/.cfg:/tmp/.cfg:rw"]
		)
		ws = Path("/tmp/ws")
		argv, _ = box.wrap(
			["agent", box.inside(ws, ws / "a" / "p.md")],
			ws,
			{"MY_KEY": "secret", "OTHER": "x", "FOAMES_BENCH_STUBS": "/workspace/s"},
			forward=("FOAMES_BENCH_STUBS",),
		)
		joined = " ".join(argv)
		self.assertIn(f"{ws.resolve()}:/workspace", argv)
		self.assertIn("--network none", joined)
		self.assertIn(f"{Path('~/.cfg').expanduser()}:/tmp/.cfg:rw", joined)
		# A key is named, so its value stays out of the command line; a harness variable is set.
		self.assertIn("-e MY_KEY", joined)
		self.assertNotIn("secret", joined)
		self.assertNotIn("OTHER", joined)
		self.assertIn("FOAMES_BENCH_STUBS=/workspace/s", joined)
		self.assertEqual(argv[-3:], ["img", "agent", "/workspace/a/p.md"])
		box._name = None

	def test_provider_credentials_require_explicit_agent_passthrough(self):
		self.assertFalse(any(name.endswith("API_KEY") for name in sandbox.DEFAULT_PASSTHROUGH))
		box = sandbox.DockerSandbox(image="img", passthrough=["ONE_PROVIDER_API_KEY"])
		argv, _ = box.wrap(
			["agent"],
			Path("/tmp/ws"),
			{"ONE_PROVIDER_API_KEY": "selected", "OTHER_PROVIDER_API_KEY": "unrelated"},
		)
		self.assertIn("ONE_PROVIDER_API_KEY", argv)
		self.assertNotIn("selected", " ".join(argv))
		self.assertNotIn("OTHER_PROVIDER_API_KEY", argv)
		box._name = None

	def test_auto_refuses_to_fall_back_to_no_sandbox(self):
		original = (sandbox.DockerSandbox.available, sandbox.UnshareSandbox.available)
		sandbox.DockerSandbox.available = sandbox.UnshareSandbox.available = lambda self: (False, "off")
		try:
			with self.assertRaises(sandbox.SandboxUnavailable):
				sandbox.make("auto", repo_root())
		finally:
			sandbox.DockerSandbox.available, sandbox.UnshareSandbox.available = original


if __name__ == "__main__":
	unittest.main()


class TestTaskFamilies(unittest.TestCase):
	"""Tasks that share a family folder (tasks/_<family>/), such as the sector case studies."""

	@staticmethod
	def sectors():
		return [t for t in tasks.all_tasks() if t.family == "sector-case-study"]

	def test_a_family_task_gets_the_family_prompt_and_rubric(self):
		task = tasks.select(["sector-311-food"])[0]
		self.assertIn("compressed air", task.prompt)
		self.assertIn("## What to deliver", task.prompt)
		self.assertIn("## How to work", task.prompt)
		self.assertEqual(task.rubric_path, task.family_path / "rubric.json")
		self.assertIsNotNone(task.module("reference"))

	def test_hidden_tests_see_shared_and_own_files(self):
		task = tasks.select(["sector-311-food"])[0]
		with tempfile.TemporaryDirectory() as tmp:
			hidden = task.hidden_dir(Path(tmp))
			for name in ("sector.json", "test_functional.py", "test_invariants.py", "_fixture.py"):
				self.assertTrue((hidden / name).exists(), name)
		self.assertEqual(tasks.select(["counter-reset"])[0].hidden_dir(Path("/nonexistent")).name, "hidden")

	def test_a_run_selects_the_core_tasks_unless_asked(self):
		core = tasks.select(None, suite="core")
		self.assertTrue(core)
		self.assertTrue(all(t.family is None for t in core))
		self.assertEqual(len(tasks.select(None, suite="sector-case-study")), len(self.sectors()))
		self.assertIn("sector-case-study", tasks.suites())

	def test_every_sector_cites_a_us_government_source_and_anonymises_the_plant(self):
		self.assertGreaterEqual(len(self.sectors()), 20)
		seen = set()
		for task in self.sectors():
			sector = json.loads((task.path / "hidden" / "sector.json").read_text(encoding="utf-8"))
			source = sector["source"]
			with self.subTest(task=task.id):
				self.assertEqual(sector["case_id"], task.id)
				self.assertTrue(source["url"].startswith("https://"))
				self.assertTrue(source["us_government_work"])
				self.assertIn(source["url"], task.prompt)
				self.assertIsInstance(sector["claim"]["value"], (int, float))
				# The plant is Plant A: the source's company appears only inside its URL.
				story = (
					(task.path / "prompt.md").read_text(encoding="utf-8").replace(source["url"], "").lower()
				)
				for name in source.get("named_organisations", []):
					self.assertNotIn(name.lower(), story)
			seen.add(task.id)
		self.assertEqual(len(seen), len(self.sectors()))
