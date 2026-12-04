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

"""CLI: python -m smells run manifest.json [--backend NAME] [--out DIR]"""

from __future__ import annotations

import argparse
import sys
import time

from .manifest import load
from .runner import run, write_result


def main(argv=None) -> int:
	t0 = time.perf_counter()
	parser = argparse.ArgumentParser(prog="smells", description="foaMES-smells benchmark harness")
	sub = parser.add_subparsers(dest="command", required=True)
	run_p = sub.add_parser("run", help="run one benchmark manifest")
	run_p.add_argument("manifest", help="path to manifest.json")
	run_p.add_argument("--backend", default="auto", help="python_ref | python_onnx | auto")
	run_p.add_argument("--out", default="results", help="output directory")
	args = parser.parse_args(argv)

	if args.command == "run":
		try:
			manifest = load(args.manifest)
			result = run(manifest, backend_name=args.backend, t0=t0)
		except (FileNotFoundError, ValueError) as e:
			print(f"smells: {e}", file=sys.stderr)
			return 2
		path = write_result(result, args.out)
		m = result["metrics"]
		lat = m["latency_ms"]
		inf_s = f"{m['inferences_per_s']:.1f}" if m["inferences_per_s"] is not None else "n/a"
		p95 = f"{lat['p95']:.2f}" if lat["p95"] is not None else "n/a"
		rss = f"{m['peak_rss_mb']:.1f}" if m["peak_rss_mb"] is not None else "n/a"
		print(
			f"{result['backend']['name']}: {inf_s} inf/s, "
			f"p95 {p95} ms, peak RSS {rss} MB, "
			f"verdict {result['verdict']} -> {path}"
		)
		return 0 if result["verdict"] != "fail" else 1
	return 2


if __name__ == "__main__":
	sys.exit(main())
