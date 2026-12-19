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

"""Prepare an explicitly priced, repeated Docker experiment; never starts model inference."""

import argparse
import copy
import json
import math
import re
import sys
from pathlib import Path

BENCH = Path(__file__).resolve().parents[1]
MODELS = {
	"codex-gpt-6.2-sol-xhigh": "gpt-6.2-sol",
	"codex-gpt-6.2-astra-xhigh": "gpt-6.2-astra",
	"codex-gpt-6.1-sol-xhigh": "gpt-6.1-sol",
}
REQUIRED_FLAGS = (
	"--json",
	"--model",
	"--config",
	"--ignore-user-config",
	"--ephemeral",
	"--dangerously-bypass-approvals-and-sandbox",
)
PRICE_KEYS = ("input_per_mtok", "cached_input_per_mtok", "output_per_mtok")


def configured_run(
	config: dict, agent: str, reps: int, cap_usd: float, prices: dict, codex_version: str, suite: str
) -> dict:
	"""Validate the experiment before writing files or starting paid calls."""
	if agent not in MODELS:
		raise ValueError("select an explicitly named Codex model; automatic fallback is not supported")
	if not isinstance(reps, int) or isinstance(reps, bool) or reps < 5:
		raise ValueError("at least five repetitions per task are required")
	if not math.isfinite(cap_usd) or cap_usd <= 0:
		raise ValueError("cap-usd must be finite and positive")
	if not re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", codex_version):
		raise ValueError("pin codex-version to an exact npm version")
	if suite not in ("core", "sector-case-study", "all"):
		raise ValueError("unknown suite")
	if any(key not in prices or not math.isfinite(prices[key]) or prices[key] < 0 for key in PRICE_KEYS):
		raise ValueError("provide finite, nonnegative input, cached-input and output tariffs")
	if not any(prices[key] > 0 for key in PRICE_KEYS):
		raise ValueError("zero placeholder tariffs cannot establish a spend estimate")
	selected = copy.deepcopy(next((row for row in config["agents"] if row["name"] == agent), None))
	if (
		selected is None
		or selected.get("model") != MODELS[agent]
		or selected.get("reasoning_effort") != "xhigh"
	):
		raise ValueError("agent configuration does not match the pinned model and effort")
	selected["prices"] = {key: prices[key] for key in PRICE_KEYS}
	return {
		"agents": [selected],
		"_experiment": {
			"model": selected["model"],
			"reasoning_effort": selected["reasoning_effort"],
			"reps": reps,
			"suite": suite,
			"cap_usd": cap_usd,
			"codex_package_version": codex_version,
			"prices_source": "operator-supplied per-million-token tariff; estimated, not a provider bill",
			"sandbox": "docker",
			"automatic_model_fallback": False,
		},
	}


def verify_cli(version_output: str, help_output: str, expected_version: str) -> None:
	"""Fail before inference if the image's CLI does not match the requested version/flags."""
	if version_output.strip() != f"codex-cli {expected_version}":
		raise ValueError("container CLI version does not match the pinned npm version")
	missing = [flag for flag in REQUIRED_FLAGS if flag not in help_output]
	if missing:
		raise ValueError("container CLI lacks required flags: " + ", ".join(missing))


def main(argv=None):
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("--agent", choices=MODELS, required=True)
	parser.add_argument("--reps", type=int, default=5)
	parser.add_argument("--suite", choices=("core", "sector-case-study", "all"), default="core")
	parser.add_argument("--cap-usd", type=float, required=True)
	parser.add_argument("--input-per-mtok", type=float, required=True)
	parser.add_argument("--cached-input-per-mtok", type=float, required=True)
	parser.add_argument("--output-per-mtok", type=float, required=True)
	parser.add_argument("--codex-version", required=True)
	parser.add_argument("--image", required=True)
	parser.add_argument(
		"--out", type=Path, required=True, help="new experiment directory; existing output is preserved"
	)
	parser.add_argument("--version-file", type=Path)
	parser.add_argument("--help-file", type=Path)
	args = parser.parse_args(argv)
	config = json.loads((BENCH / "agents.json").read_text(encoding="utf-8"))
	try:
		selected = configured_run(
			config,
			args.agent,
			args.reps,
			args.cap_usd,
			{
				"input_per_mtok": args.input_per_mtok,
				"cached_input_per_mtok": args.cached_input_per_mtok,
				"output_per_mtok": args.output_per_mtok,
			},
			args.codex_version,
			args.suite,
		)
		if bool(args.version_file) != bool(args.help_file):
			raise ValueError("supply both version-file and help-file to verify the container CLI")
		if args.version_file:  # files the operator names on the command line
			verify_cli(
				args.version_file.read_text(encoding="utf-8"),  # NOSONAR
				args.help_file.read_text(encoding="utf-8"),  # NOSONAR
				args.codex_version,
			)
	except ValueError as e:
		parser.error(str(e))
	if args.out.exists():
		parser.error("out already exists; choose a fresh directory to preserve previous runs")
	args.out.mkdir(parents=True)
	config_path = args.out.resolve() / "agents.json"
	config_path.write_text(json.dumps(selected, indent=1), encoding="utf-8")
	plan = {
		**selected["_experiment"],
		"agent": args.agent,
		"image": args.image,
		"cli_preflight_verified": bool(args.version_file),
		"command": [
			sys.executable,
			"-m",
			"foames_bench",
			"--agents-file",
			str(config_path),
			"run",
			"--agents",
			args.agent,
			"--suite",
			args.suite,
			"--reps",
			str(args.reps),
			"--cap-usd",
			str(args.cap_usd),
			"--sandbox",
			"docker",
			"--sandbox-image",
			args.image,
			"--out",
			str(args.out.resolve() / "run"),
		],
	}
	(args.out / "run-plan.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
	print(json.dumps(plan, indent=1))
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
