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

"""Pinned argv and runtime evidence through scripted commands, without model inference."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from foames_bench import agents, runner, sandbox, tasks
from foames_bench.paths import BENCH_ROOT, repo_root
from foames_bench.sandbox import NoSandbox


class TestCodexConfig(unittest.TestCase):
	def test_named_models_pin_exact_model_effort_and_current_cli_flags(self):
		config = agents.load()
		for name, model in (
			("codex-gpt-6.2-sol-xhigh", "gpt-6.2-sol"),
			("codex-gpt-6.2-astra-xhigh", "gpt-6.2-astra"),
			("codex-gpt-6.1-sol-xhigh", "gpt-6.1-sol"),
			("codex-frontier", "gpt-6.2-astra"),
		):
			with self.subTest(agent=name):
				agent = config[name]
				argv = [
					agents._expand(arg, {"model": agent.model, "reasoning_effort": agent.reasoning_effort})
					for arg in agent.command
				]
				self.assertEqual(agent.model, model)
				self.assertEqual(argv[argv.index("--model") + 1], model)
				self.assertEqual(argv[argv.index("--config") + 1], 'model_reasoning_effort="xhigh"')
				self.assertNotIn("--full-auto", argv)
				self.assertIn("--ignore-user-config", argv)
				self.assertIn("--dangerously-bypass-approvals-and-sandbox", argv)
				self.assertEqual(agent.version_command, ["codex", "--version"])
				self.assertIsNone(agent.prices)
				self.assertIsNone(agent.fixed_cost_usd)
				self.assertEqual(agent.sandbox, {"env": ["CODEX_API_KEY"]})
				self.assertNotIn("CODEX_API_KEY", agent.env)

	def test_codex_key_is_forwarded_by_name_only_to_explicit_codex_agents(self):
		secret = "synthetic-auth-value"
		config = agents.load()
		self.assertNotIn("CODEX_API_KEY", sandbox.DEFAULT_PASSTHROUGH)
		for name in (
			"codex-frontier",
			"codex-gpt-6.2-sol-xhigh",
			"codex-gpt-6.2-astra-xhigh",
			"codex-gpt-6.1-sol-xhigh",
		):
			with (
				self.subTest(agent=name),
				patch.object(sandbox.DockerSandbox, "available", return_value=(True, "synthetic")),
			):
				box = sandbox.make("docker", repo_root(), config[name])
				argv, _ = box.wrap(["codex", "--version"], Path.cwd(), {"CODEX_API_KEY": secret})
				box._name = None
				self.assertIn("CODEX_API_KEY", argv)
				self.assertEqual(argv[argv.index("CODEX_API_KEY") - 1], "-e")
				self.assertNotIn(secret, " ".join(argv))
		with patch.object(sandbox.DockerSandbox, "available", return_value=(True, "synthetic")):
			box = sandbox.make("docker", repo_root(), agents.Agent(name="unrelated", command=["other-agent"]))
			argv, _ = box.wrap(["other-agent"], Path.cwd(), {"CODEX_API_KEY": secret})
			box._name = None
		self.assertNotIn("CODEX_API_KEY", argv)
		self.assertNotIn(secret, " ".join(argv))

	def test_workflow_maps_the_secret_only_on_the_inference_step(self):
		text = (BENCH_ROOT.parent / ".github/workflows/codex-benchmark.yml").read_text(encoding="utf-8")
		steps = text.split("      - ")
		inference = next(  # skipcq: PTC-W0063 -- lookup: StopIteration is the intended failure signal
			step
			for step in steps
			if step.startswith("name: Verify the container CLI and run the Docker experiment")
		)
		mapping = "CODEX_API_KEY: ${{ secrets.OPENAI_API_KEY }}"
		self.assertEqual(text.count(mapping), 1)
		self.assertIn("          " + mapping, inference)
		self.assertNotIn("secrets.OPENAI_API_KEY", text.replace(inference, ""))
		self.assertIn("if not os.environ.get('CODEX_API_KEY'):", inference)
		self.assertNotIn("os.environ.get('OPENAI_API_KEY')", inference)
		self.assertIn("        timeout-minutes: 340", inference)
		self.assertIn("    timeout-minutes: 360", text)
		self.assertIn("if: always() && steps.plan.outputs.out != ''", text)

	def test_runtime_records_do_not_include_the_credential_value(self):
		secret = "synthetic-auth-value"
		agent = agents.Agent(
			name="synthetic",
			command=[sys.executable, "-c", "print('agent done')"],
			version_command=[sys.executable, "-c", "print('synthetic-cli 1.0')"],
			sandbox={"env": ["CODEX_API_KEY"]},
		)
		# Replace the mapping without clearing native Windows environment variables: empty
		# GIT_CONFIG_VALUE_* entries must survive for later real Git subprocess tests.
		with (
			tempfile.TemporaryDirectory() as tmp,
			patch.object(agents.os, "environ", {**os.environ, "CODEX_API_KEY": secret}),
		):
			root = Path(tmp)
			ws = root / "workspace"
			out = root / "out"
			ws.mkdir()
			out.mkdir()
			result = agents.run(agent, SimpleNamespace(prompt="public fixture", budget_seconds=10), ws, out)
			self.assertEqual(result.exit_code, 0)
			for name in ("runtime.json", "agent.stdout", "agent.stderr"):
				self.assertNotIn(secret, (out / name).read_text(encoding="utf-8"))

	def test_legacy_config_without_provenance_fields_still_loads(self):
		with tempfile.TemporaryDirectory() as tmp:
			file = Path(tmp) / "agents.json"
			file.write_text(
				json.dumps({"agents": [{"name": "legacy", "command": ["legacy-cli"]}]}), encoding="utf-8"
			)
			agent = agents.load(file)["legacy"]
		self.assertEqual(agent.reasoning_effort, "")
		self.assertEqual(agent.version_command, [])

	def test_probe_and_agent_use_the_same_sandbox_and_expanded_values(self):
		class RecordingSandbox(NoSandbox):
			def __init__(self):
				self.commands = []
				self.cleanups = 0

			def wrap(self, argv, workspace, env, forward=()):
				self.commands.append(argv)
				return argv, env

			def cleanup(self):
				self.cleanups += 1

		agent = agents.Agent(
			name="synthetic",
			command=[sys.executable, "-c", "print('agent done')", "{model}", "{reasoning_effort}"],
			model="pinned-model",
			reasoning_effort="high",
			version_command=[sys.executable, "-c", "print('synthetic-cli 1.0')"],
		)
		with tempfile.TemporaryDirectory() as tmp:
			root = Path(tmp)
			ws, out = root / "workspace", root / "out"
			ws.mkdir()
			out.mkdir()
			box = RecordingSandbox()
			result = agents.run(
				agent, SimpleNamespace(prompt="public fixture", budget_seconds=10), ws, out, sandbox=box
			)
			runtime = json.loads((out / "runtime.json").read_text(encoding="utf-8"))
			self.assertEqual(runtime, result.runtime)
		self.assertEqual(result.exit_code, 0)
		self.assertEqual(runtime["version_probe"]["version"], "synthetic-cli 1.0")
		self.assertEqual(runtime["command"][-2:], ["pinned-model", "high"])
		self.assertEqual(box.commands[0], agent.version_command)
		self.assertEqual(box.commands[1], runtime["command"])
		self.assertEqual(box.cleanups, 2)

	def test_failed_version_probe_stops_before_agent_execution(self):
		agent = agents.Agent(
			name="missing-version",
			command=["must-not-run"],
			version_command=[sys.executable, "-c", "import sys; sys.exit(7)"],
		)
		with tempfile.TemporaryDirectory() as tmp:
			root = Path(tmp)
			ws = root / "workspace"
			out = root / "out"
			ws.mkdir()
			out.mkdir()
			result = agents.run(agent, SimpleNamespace(prompt="fixture", budget_seconds=10), ws, out)
		self.assertEqual(result.exit_code, 7)
		self.assertIsNone(result.runtime["version_probe"]["version"])
		self.assertEqual(result.stdout, "")

	def test_missing_and_timed_out_probes_preserve_the_failure(self):
		for failure in (FileNotFoundError("missing"), subprocess.TimeoutExpired(["version"], 30)):
			with self.subTest(failure=type(failure).__name__):
				with patch.object(agents.subprocess, "run", side_effect=failure):
					result = agents._probe_version(["version"], Path.cwd(), NoSandbox(), {})
				self.assertIsNone(result["version"])
				self.assertIn("error", result)
				self.assertEqual(result["timed_out"], isinstance(failure, subprocess.TimeoutExpired))

	def test_result_and_manifest_retain_runtime_provenance(self):
		fix = "from pathlib import Path; p=Path('foames/foames_mes/counters.py'); p.write_text(p.read_text().replace('return float(current)', 'return 0.0'))"
		agent = agents.Agent(
			name="synthetic-provenance",
			command=[sys.executable, "-c", fix, "{model}", "{reasoning_effort}"],
			model="pinned-model",
			reasoning_effort="high",
			version_command=[sys.executable, "-c", "print('synthetic-cli 1.0')"],
		)
		with tempfile.TemporaryDirectory() as tmp:
			out = Path(tmp) / "run"
			rows = runner.run(
				tasks.select(["counter-reset"]), [agent], repo_root(), out, log=lambda *a, **k: None
			)
			manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
		self.assertTrue(rows[0]["scores"]["success"])
		self.assertEqual((rows[0]["model"], rows[0]["reasoning_effort"]), ("pinned-model", "high"))
		self.assertEqual(rows[0]["runtime"]["command"][-2:], ["pinned-model", "high"])
		self.assertEqual(rows[0]["runtime"]["version_probe"]["version"], "synthetic-cli 1.0")
		self.assertEqual(manifest["agents"][0]["command"], agent.command)
		self.assertEqual(manifest["agents"][0]["version_command"], agent.version_command)

	def test_docker_probe_and_agent_are_isolated_without_provider_calls(self):
		box = sandbox.DockerSandbox(
			image=os.environ.get("FOAMES_BENCH_TEST_IMAGE", sandbox.DEFAULT_IMAGE), network="none"
		)
		available, reason = box.available()
		if not available:
			self.skipTest(reason)
		task = tasks.select(["counter-reset"])[0]
		hidden = task.path / "hidden/test_invariants.py"
		fix = "import json,sys; from pathlib import Path; p=Path('foames/foames_mes/counters.py'); p.write_text(p.read_text().replace('return float(current)', 'return 0.0')); Path('probe.json').write_text(json.dumps({'hidden':Path(sys.argv[1]).exists()}))"
		agent = agents.Agent(
			name="synthetic-no-model",
			command=["python3", "-c", fix, str(hidden)],
			model="synthetic-no-model",
			reasoning_effort="high",
			version_command=["python3", "--version"],
		)
		with tempfile.TemporaryDirectory() as tmp:
			out = Path(tmp) / "rep-1"
			row = runner.run_one(task, agent, repo_root(), out, keep_workspace=True, sandbox=box)
			seen = json.loads((out / "workspace/probe.json").read_text(encoding="utf-8"))
		self.assertTrue(row["scores"]["success"], row["scores"])
		self.assertEqual(row["sandbox"], "docker")
		self.assertEqual(seen, {"hidden": False})
		self.assertEqual(row["runtime"]["version_probe"]["command"], ["python3", "--version"])
		self.assertTrue(row["runtime"]["version_probe"]["version"].startswith("Python 3."))
