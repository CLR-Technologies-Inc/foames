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

"""Command line for the OpenFOAM runner/provider.

	python -m foames_openfoam serve --config openfoam.json [--port 8765]
	python -m foames_openfoam run --config openfoam.json --case pitzdaily [--params '{"end_time": 300}']
	python -m foames_openfoam cases

`serve` starts the provider HTTP API. `run` executes one case synchronously in
the foreground (for smoke tests and the worker container's own checks).
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys

from foames_openfoam.cases import BUILTIN_CASES
from foames_openfoam.manifest import ManifestError, validate_manifest
from foames_openfoam.runner import RunnerError, run_case
from foames_openfoam.service import (
	DEFAULT_MAX_ACTIVE_RUNS,
	DEFAULT_MAX_QUEUED_RUNS,
	DEFAULT_MAX_REQUEST_THREADS,
	DEFAULT_MAX_RETAINED_RUNS,
	DEFAULT_MAX_RUN_BYTES,
	DEFAULT_MAX_STORAGE_BYTES,
	DEFAULT_REQUEST_TIMEOUT,
	DEFAULT_RETENTION_SECONDS,
	Provider,
	serve,
)

DEFAULT_TUTORIALS = os.environ.get("FOAM_TUTORIALS", "")


def _config(path: str) -> dict:
	if not path:
		return {}
	with open(path, encoding="utf-8") as f:  # nosemgrep  # NOSONAR
		return json.load(f)


def build_parser() -> argparse.ArgumentParser:
	parser = argparse.ArgumentParser(prog="python -m foames_openfoam", description=__doc__.splitlines()[0])
	sub = parser.add_subparsers(dest="command", required=True)
	for name in ("serve", "run", "cases"):
		p = sub.add_parser(name)
		p.add_argument("--config", default="", help="JSON configuration")
	serve_p = sub.choices["serve"]
	serve_p.add_argument("--host", default="127.0.0.1")
	serve_p.add_argument("--port", type=int, default=8765)
	serve_p.add_argument(
		"--allow-insecure-loopback",
		action="store_true",
		help="allow tokenless development only when --host is loopback",
	)
	run_p = sub.choices["run"]
	run_p.add_argument("--case", required=True)
	run_p.add_argument("--params", default="{}", help="JSON object of numeric params")
	return parser


def _exit_on_termination() -> None:
	"""Turn SIGTERM (service stop) and SIGHUP (closed terminal) into a normal exit, so running
	solvers are stopped on the way out instead of outliving the process."""

	def _exit(signum, _frame):
		raise SystemExit(128 + signum)

	for name in ("SIGTERM", "SIGHUP"):
		sig = getattr(signal, name, None)
		if sig is not None:
			signal.signal(sig, _exit)


def main(argv=None) -> int:
	args = build_parser().parse_args(argv)
	_exit_on_termination()
	cfg = _config(args.config)
	work_root = cfg.get("work_root") or os.path.join(os.getcwd(), "openfoam-work")
	tutorials = cfg.get("tutorials_root") or DEFAULT_TUTORIALS
	if args.command == "cases":
		for spec in BUILTIN_CASES.values():
			print(f"{spec.name}: {spec.solver} ({spec.tutorial}) params={','.join(spec.params) or '-'}")
		return 0
	if args.command == "serve":
		if not tutorials:
			print("tutorials_root (or FOAM_TUTORIALS) is required", file=sys.stderr)
			return 2
		try:
			provider = Provider(
				work_root,
				tutorials,
				token=os.environ.get(cfg.get("token_env") or "FOAMES_OPENFOAM_TOKEN", ""),
				command_timeout=float(cfg.get("command_timeout", 3600)),
				run_timeout=float(cfg.get("run_timeout", 14400)),
				solver_version=str(cfg.get("solver_version", "")),
				max_active_runs=int(cfg.get("max_active_runs", DEFAULT_MAX_ACTIVE_RUNS)),
				max_queued_runs=int(cfg.get("max_queued_runs", DEFAULT_MAX_QUEUED_RUNS)),
				max_run_bytes=int(cfg.get("max_run_bytes", DEFAULT_MAX_RUN_BYTES)),
				max_storage_bytes=int(cfg.get("max_storage_bytes", DEFAULT_MAX_STORAGE_BYTES)),
				max_retained_runs=int(cfg.get("max_retained_runs", DEFAULT_MAX_RETAINED_RUNS)),
				retention_seconds=float(cfg.get("retention_seconds", DEFAULT_RETENTION_SECONDS)),
			)
			serve(
				provider,
				host=args.host,
				port=args.port,
				allow_insecure_loopback=args.allow_insecure_loopback,
				max_request_threads=int(cfg.get("max_request_threads", DEFAULT_MAX_REQUEST_THREADS)),
				request_timeout=float(cfg.get("request_timeout", DEFAULT_REQUEST_TIMEOUT)),
			)
		except ValueError as e:
			print(f"configuration: {e}", file=sys.stderr)
			return 2
		return 0
	# run
	try:
		params = json.loads(args.params)
	except ValueError as e:
		print(f"--params is not valid JSON: {e}", file=sys.stderr)
		return 2
	try:
		manifest = validate_manifest({"case": args.case, "params": params}, known_cases=tuple(BUILTIN_CASES))
	except ManifestError as e:
		print(str(e), file=sys.stderr)
		return 2
	spec = BUILTIN_CASES[manifest["case"]]
	work_dir = os.path.join(work_root, "cli", manifest["case"])
	try:
		result = run_case(spec, manifest["params"], work_dir, tutorials_root=tutorials)
	except RunnerError as e:
		print(f"runner: {e}", file=sys.stderr)
		return 1
	print(json.dumps(result, indent=1, sort_keys=True))
	return 0 if result.get("status") == "succeeded" else 1


if __name__ == "__main__":
	sys.exit(main())
