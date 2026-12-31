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

"""Seven-job sequencing problems for one machine with family setups and due dates."""

import importlib.util
from pathlib import Path

from foames_ai_tasks.synth import Rng

_spec = importlib.util.spec_from_file_location("_fat_rl_cell", Path(__file__).with_name("cell.py"))
cell = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cell)


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	for s, n in (("dev", 20), ("test", 30)):
		for k in range(1, n + 1):
			setup_min = rng.choice([10, 15, 20])
			jobs = []
			for i in range(1, 8):
				minutes = rng.randint(10, 60)
				jobs.append(
					{
						"id": f"J{i}",
						"family": rng.choice("ABC"),
						"minutes": minutes,
						"due": rng.randint(30, 260),
						"weight": rng.choice([1, 1, 2, 3]),
					}
				)
			order, ret = cell.best_order(jobs, setup_min)
			edd = cell.schedule_return(jobs, cell.edd_order(jobs), setup_min)
			worst = cell.schedule_return(jobs, list(reversed(cell.edd_order(jobs))), setup_min)
			rows.append(
				{
					"id": f"rl-{s}-{k:03d}",
					"split": s,
					"group": f"shift-{s}-{k:03d}",
					"input": {"jobs": jobs, "setup_minutes": setup_min},
					"reference": {
						"optimal_order": order,
						"optimal_return": ret,
						"edd_return": edd,
						"failure_return": worst,
					},
				}
			)
	return rows
