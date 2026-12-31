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

"""Share of episodes that place the part in the target; collision rate and steps as
secondaries. Actions are replayed in the simulation to score them."""

import importlib.util
from pathlib import Path

from foames_ai_tasks.scoring import Malformed
from foames_ai_tasks.taskkit import example, item, mean

_spec = importlib.util.spec_from_file_location("_fat_robot_sim", Path(__file__).with_name("sim.py"))
sim = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sim)

METRICS = {
	"success_rate": {
		"higher_is_better": True,
		"description": "Share of episodes that release the part inside the target circle.",
	},
	"collision_rate": {
		"higher_is_better": False,
		"description": "Share of episodes that enter the keep-out zone.",
	},
	"mean_steps": {
		"higher_is_better": False,
		"description": "Mean steps per episode; failed episodes count 60.",
	},
}
MAX_STEPS = 60


def make_env(item):
	return sim.Sim(item.input, MAX_STEPS)


def check(pred, item, ctx):
	env = make_env(item)
	for a in pred["actions"]:
		if env.done:
			raise Malformed("actions continue after the episode ended")
		env.step(a)
	pred = dict(pred)
	pred["_outcome"] = env.outcome or "timeout"
	pred["_steps"] = env.steps
	return pred


def item_stats(pred, item, ctx):
	if pred is None:
		return {"success": 0.0, "collision": 0.0, "steps": MAX_STEPS}
	ok = pred["_outcome"] == "success"
	return {
		"success": 1.0 if ok else 0.0,
		"collision": 1.0 if pred["_outcome"] == "collision" else 0.0,
		"steps": pred["_steps"] if ok else MAX_STEPS,
	}


def aggregate(stats, items, ctx):
	return {
		"success_rate": mean([s["success"] for s in stats]),
		"collision_rate": mean([s["collision"] for s in stats]),
		"mean_steps": mean([s["steps"] for s in stats]),
	}


def oracle_policy(item, observation):
	return sim.scripted(observation, avoid=True)


def oracle(item, out_dir, ctx):
	env = make_env(item)
	actions = []
	while not env.done:
		a = oracle_policy(item, env.observe())
		env.step(a)
		actions.append(a)
	return {"actions": actions}


def examples(ctx):
	cfg = {
		"gripper": [10.0, 10.0],
		"part": [20.0, 10.0],
		"target": [30.0, 10.0],
		"target_radius": 4.0,
		"keep_out": [80.0, 80.0, 90.0, 90.0],
	}
	it = item("x1", cfg, {"solvable": True})
	right = [
		{"dx": 5, "dy": 0, "grip": False},
		{"dx": 5, "dy": 0, "grip": True},
		{"dx": 5, "dy": 0, "grip": True},
		{"dx": 5, "dy": 0, "grip": False},
	]
	short = [
		{"dx": 5, "dy": 0, "grip": False},
		{"dx": 5, "dy": 0, "grip": True},
		{"dx": 5, "dy": 0, "grip": False},
	]  # drops at x = 25
	return [
		example(
			"pick and place in four steps",
			"correct",
			[it],
			[{"actions": right}],
			{"success_rate": 1.0, "collision_rate": 0.0, "mean_steps": 4.0},
		),
		example(
			"released 5 mm short",
			"incorrect",
			[it],
			[{"actions": short}],
			{"success_rate": 0.0, "mean_steps": 60.0},
		),
		example(
			"action without grip",
			"malformed",
			[it],
			[{"actions": [{"dx": 1, "dy": 0}]}],
			{"success_rate": 0.0},
		),
	]
