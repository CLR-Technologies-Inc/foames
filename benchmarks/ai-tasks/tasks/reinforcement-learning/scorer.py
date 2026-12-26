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

"""Mean episode return (minus weighted tardiness); regret against the optimum and gain over
the earliest-due-date dispatch rule as secondaries."""

import importlib.util
from pathlib import Path

from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, mean

_spec = importlib.util.spec_from_file_location("_fat_rl_cell", Path(__file__).with_name("cell.py"))
cell = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cell)

METRICS = {
	"mean_return": {
		"higher_is_better": True,
		"description": "Mean over episodes of minus the total weighted tardiness (minutes x weight).",
	},
	"mean_regret": {
		"higher_is_better": False,
		"description": "Mean of the optimal return minus the episode's return.",
	},
	"gain_over_edd": {
		"higher_is_better": True,
		"description": "Mean of the episode's return minus the earliest-due-date rule's return.",
	},
}
ORACLE = {"metric": "mean_regret", "max": 1e-9}


def make_env(item):
	return cell.Cell(item.input)


def _replay(actions, item):
	env = make_env(item)
	for a in actions:
		if env.done:
			raise Malformed("more actions than jobs")
		env.step(a)
	if not env.done:
		raise Malformed(f"episode ended with {len(env.observe()['remaining'])} jobs unscheduled")
	return env.ret


def check(pred, item, ctx):
	pred = dict(pred)
	pred["_return"] = _replay(pred["actions"], item)
	return pred


def item_stats(pred, item, ctx):
	ref = item.reference
	ret = ref["failure_return"] if pred is None else pred["_return"]  # failed: latest-due-first order
	return {"ret": ret, "regret": ref["optimal_return"] - ret, "gain": ret - ref["edd_return"]}


def aggregate(stats, items, ctx):
	return {
		"mean_return": mean([s["ret"] for s in stats]),
		"mean_regret": mean([s["regret"] for s in stats]),
		"gain_over_edd": mean([s["gain"] for s in stats]),
	}


def oracle_policy(item, observation):
	done = len(item.reference["optimal_order"]) - len(observation["remaining"])
	return {"job": item.reference["optimal_order"][done]}


def oracle(item, out_dir, ctx):
	return {"actions": [{"job": j} for j in item.reference["optimal_order"]]}


def examples(ctx):
	jobs = [
		{"id": "J1", "family": "A", "minutes": 30, "due": 30, "weight": 1},
		{"id": "J2", "family": "B", "minutes": 10, "due": 10, "weight": 3},
	]
	# J2 then J1: J2 ends 10 (on time), setup 5, J1 ends 45 -> 15 late x 1 = -15.
	# J1 then J2: J1 ends 30 (on time), J2 ends 45 -> 35 late x 3 = -105.
	ref = {
		"optimal_order": ["J2", "J1"],
		"optimal_return": -15.0,
		"edd_return": -15.0,
		"failure_return": -105.0,
	}
	it = item("x1", {"jobs": jobs, "setup_minutes": 5}, ref)
	return [
		example(
			"optimal order",
			"correct",
			[it],
			[{"actions": [{"job": "J2"}, {"job": "J1"}]}],
			{"mean_return": -15.0, "mean_regret": 0.0, "gain_over_edd": 0.0},
		),
		example(
			"long job first",
			"incorrect",
			[it],
			[{"actions": [{"job": "J1"}, {"job": "J2"}]}],
			{"mean_return": -105.0, "mean_regret": 90.0, "gain_over_edd": -90.0},
		),
		example(
			"job run twice",
			"malformed",
			[it],
			[{"actions": [{"job": "J1"}, {"job": "J1"}]}],
			{"mean_return": -105.0},
		),
	]
