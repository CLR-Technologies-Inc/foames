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

"""Repeated-run input validation and CLI planning do not start a provider request."""

import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from foames_bench.paths import BENCH_ROOT

SCRIPT = BENCH_ROOT / "scripts/configure_codex_run.py"
_spec = importlib.util.spec_from_file_location("configure_codex_run", SCRIPT)
plan = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(plan)


class TestCodexPlan(unittest.TestCase):
	def setUp(self):
		self.config = json.loads((BENCH_ROOT / "agents.json").read_text(encoding="utf-8"))
		self.values = {
			"config": self.config,
			"agent": "codex-gpt-6.2-sol-xhigh",
			"reps": 5,
			"cap_usd": 5.0,
			"prices": {"input_per_mtok": 1.0, "cached_input_per_mtok": 0.1, "output_per_mtok": 2.0},
			"codex_version": "0.172.0",
			"suite": "core",
		}

	def test_configure_preserves_model_and_original_config(self):
		before = copy.deepcopy(self.config)
		result = plan.configured_run(**self.values)
		self.assertEqual(result["agents"][0]["model"], "gpt-6.2-sol")
		self.assertEqual(result["agents"][0]["reasoning_effort"], "xhigh")
		self.assertEqual(result["_experiment"]["sandbox"], "docker")
		self.assertFalse(result["_experiment"]["automatic_model_fallback"])
		self.assertEqual(self.config, before)

	def test_invalid_repetitions_versions_caps_and_tariffs_are_rejected(self):
		for field, value in (
			("reps", 4),
			("reps", True),
			("codex_version", "latest"),
			("codex_version", "0.172.0; echo injected"),
			("agent", "codex-frontier"),
			("cap_usd", 0),
			("cap_usd", float("nan")),
			("prices", {}),
			("prices", dict.fromkeys(plan.PRICE_KEYS, 0.0)),
			("prices", {**self.values["prices"], "output_per_mtok": float("inf")}),
		):
			with self.subTest(field=field, value=value), self.assertRaises(ValueError):
				plan.configured_run(**{**self.values, field: value})

	def test_cli_mismatch_or_missing_flags_stops_preflight(self):
		help_text = " ".join(plan.REQUIRED_FLAGS)
		plan.verify_cli("codex-cli 0.172.0\n", help_text, "0.172.0")
		with self.assertRaises(ValueError):
			plan.verify_cli("codex-cli 0.171.0", help_text, "0.172.0")
		with self.assertRaises(ValueError):
			plan.verify_cli("codex-cli 0.172.0", "--model --json", "0.172.0")

	def test_real_cli_writes_a_docker_only_plan_and_refuses_overwrite(self):
		with tempfile.TemporaryDirectory() as tmp:
			out = Path(tmp) / "experiment"
			command = [
				sys.executable,
				str(SCRIPT),
				"--agent",
				self.values["agent"],
				"--reps",
				"5",
				"--cap-usd",
				"5",
				"--input-per-mtok",
				"1",
				"--cached-input-per-mtok",
				"0.1",
				"--output-per-mtok",
				"2",
				"--codex-version",
				"0.172.0",
				"--image",
				"synthetic-image",
				"--out",
				str(out),
			]
			first = subprocess.run(command, capture_output=True, text=True, check=False)
			self.assertEqual(first.returncode, 0, first.stderr)
			generated = json.loads((out / "run-plan.json").read_text(encoding="utf-8"))
			argv = generated["command"]
			self.assertEqual(argv[argv.index("--sandbox") + 1], "docker")
			self.assertEqual(argv[argv.index("--reps") + 1], "5")
			self.assertFalse((out / "run").exists(), "planning must not start model calls")
			previous = (out / "run-plan.json").read_bytes()
			second = subprocess.run(command, capture_output=True, text=True, check=False)
			self.assertNotEqual(second.returncode, 0)
			self.assertEqual((out / "run-plan.json").read_bytes(), previous)
