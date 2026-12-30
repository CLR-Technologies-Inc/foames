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


"""Check the Inspect logs of a Hawk smoke run of the FoaMES benchmark.

  HAWK_LOG_ROOTS="$RUNNER_TEMP/hawk-logs:$HOME" python benchmarks/scripts/check_hawk_smoke.py

Finds the newest .eval or .json Inspect log of the benchmark under the directories in $HAWK_LOG_ROOTS
(separated by the path separator; default: the working directory), so older runs in the same
directories never count, and requires the no-op control: every expected task present exactly once, every sample graded by the FoaMES grader (its scores in the metadata) as a failure, and no sample error.
Prints a summary line per sample and exits non-zero when any requirement is unmet.
"""

from __future__ import annotations

import os
import sys
from collections import Counter
from pathlib import Path

EXPECTED = {"counter-reset", "oee-unknown-time"}


def _logs() -> list[Path]:
	roots = [Path(p) for p in os.environ.get("HAWK_LOG_ROOTS", ".").split(os.pathsep) if p]
	found: list[Path] = []
	for root in roots:
		if root.is_dir():
			for pattern in ("*.eval", "*.json"):
				found.extend(
					p for p in root.rglob(pattern) if "foames-bench" in p.name or "foames_bench" in p.name
				)
	return sorted(set(found), key=lambda p: p.stat().st_mtime)


def _check_sample(sample) -> list[str]:
	"""Print one sample's summary and return what it fails of the no-op control."""
	scores = list((sample.scores or {}).values())
	first = scores[0] if scores else None
	answer = first.answer if first else None
	print(f"  {sample.id}: answer {answer}, value {first.value if first else None}")
	if first and first.explanation:
		print(f"    {first.explanation[:2000]}")
	problems = []
	if first is None or "success" not in (first.metadata or {}):
		problems.append(f"{sample.id}: the FoaMES grader never ran (see the explanation above)")
	if sample.error:
		problems.append(f"{sample.id}: error {sample.error.message}")
	if answer != "fail":
		problems.append(f"{sample.id}: the no-op attempt scored {answer!r}, expected 'fail'")
	return problems


def _check_log(log_path: Path, seen: Counter) -> list[str]:
	"""Check one Inspect log, counting its sample ids in ``seen``."""
	from inspect_ai.log import read_eval_log

	log = read_eval_log(str(log_path))
	print(f"{log_path}: status {log.status}")
	problems = [] if log.status == "success" else [f"{log_path.name}: status {log.status}"]
	for sample in log.samples or []:
		seen[str(sample.id)] += 1
		problems.extend(_check_sample(sample))
	return problems


def main() -> int:
	logs = _logs()
	if not logs:
		print("no foames_bench Inspect log found under HAWK_LOG_ROOTS")
		return 1
	seen: Counter = Counter()
	problems = _check_log(logs[-1], seen)
	missing = EXPECTED - set(seen)
	if missing:
		problems.append(f"tasks missing from the log: {', '.join(sorted(missing))}")
	repeated = sorted(task for task in EXPECTED if seen[task] > 1)
	if repeated:
		problems.append(f"tasks graded more than once: {', '.join(repeated)}")
	for problem in problems:
		print(f"FAIL {problem}")
	if not problems:
		print(f"Hawk smoke run passed: {sum(seen.values())} samples, all scored as no-op failures")
	return 1 if problems else 0


if __name__ == "__main__":
	sys.exit(main())
