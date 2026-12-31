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

"""A 2D pick-and-place simulation: move the gripper, grip the part, avoid the keep-out zone,
release the part inside the target circle. Shared by the generator, scorer and baseline."""

import math

MAX_STEP = 5.0  # mm per step
GRIP_REACH = 2.0
SIZE = 100.0


class Sim:
	def __init__(self, config, max_steps=60):
		self.cfg = config
		self.gripper = list(config["gripper"])
		self.part = list(config["part"])
		self.holding = False
		self.steps = 0
		self.max_steps = max_steps
		self.outcome = None  # "success", "collision", "dropped" or "timeout"

	@property
	def done(self):
		return self.outcome is not None

	def observe(self):
		return {
			"gripper": [round(v, 3) for v in self.gripper],
			"holding": self.holding,
			"part": [round(v, 3) for v in self.part],
			"target": self.cfg["target"],
			"target_radius": self.cfg["target_radius"],
			"keep_out": self.cfg["keep_out"],
			"step": self.steps,
		}

	def step(self, action):
		from foames_ai_tasks.scoring import Malformed

		try:
			dx, dy, grip = float(action["dx"]), float(action["dy"]), bool(action["grip"])
		except (KeyError, TypeError, ValueError):
			raise Malformed(f"action {action!r} needs dx, dy and grip") from None
		if not (math.isfinite(dx) and math.isfinite(dy)):
			raise Malformed("non-finite move")
		n = math.hypot(dx, dy)
		if n > MAX_STEP:
			dx, dy = dx * MAX_STEP / n, dy * MAX_STEP / n
		self.gripper = [min(SIZE, max(0.0, self.gripper[0] + dx)), min(SIZE, max(0.0, self.gripper[1] + dy))]
		self.steps += 1
		x0, y0, x1, y1 = self.cfg["keep_out"]
		if x0 <= self.gripper[0] <= x1 and y0 <= self.gripper[1] <= y1:
			self.outcome = "collision"
			return
		if self.holding:
			self.part = list(self.gripper)
			if not grip:
				self.holding = False
				tx, ty = self.cfg["target"]
				self.outcome = (
					"success"
					if math.hypot(self.part[0] - tx, self.part[1] - ty) <= self.cfg["target_radius"]
					else "dropped"
				)
				return
		elif (
			grip and math.hypot(self.gripper[0] - self.part[0], self.gripper[1] - self.part[1]) <= GRIP_REACH
		):
			self.holding = True
		if self.steps >= self.max_steps:
			self.outcome = "timeout"


def _crosses(a, b, box, margin=1.0):
	"""Whether segment a-b passes through the box grown by margin (sampled finely)."""
	x0, y0, x1, y1 = box
	for k in range(101):
		t = k / 100
		x, y = a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])
		if x0 - margin <= x <= x1 + margin and y0 - margin <= y <= y1 + margin:
			return True
	return False


def plan(start, goal, box, margin=4.0):
	"""Waypoints from start to goal around the box: direct, or via one or two box corners."""
	if not _crosses(start, goal, box):
		return [goal]
	x0, y0, x1, y1 = box
	corners = [
		(x0 - margin, y0 - margin),
		(x1 + margin, y0 - margin),
		(x1 + margin, y1 + margin),
		(x0 - margin, y1 + margin),
	]
	corners = [c for c in corners if 0 <= c[0] <= SIZE and 0 <= c[1] <= SIZE]
	best = None
	for c in corners:
		if not _crosses(start, c, box) and not _crosses(c, goal, box):
			d = math.dist(start, c) + math.dist(c, goal)
			if best is None or d < best[0]:
				best = (d, [c, goal])
	if best:
		return best[1]
	for c in corners:
		for e in corners:
			if (
				c != e
				and not _crosses(start, c, box)
				and not _crosses(c, e, box)
				and not _crosses(e, goal, box)
			):
				d = math.dist(start, c) + math.dist(c, e) + math.dist(e, goal)
				if best is None or d < best[0]:
					best = (d, [c, e, goal])
	return best[1] if best else [goal]


def toward(pos, point):
	dx, dy = point[0] - pos[0], point[1] - pos[1]
	n = math.hypot(dx, dy)
	if n > MAX_STEP:
		dx, dy = dx * MAX_STEP / n, dy * MAX_STEP / n
	return dx, dy


def scripted(observation, avoid=True):
	"""A pick-and-place policy: plan around the keep-out zone (or not), grip, carry, release."""
	g, part, target = observation["gripper"], observation["part"], observation["target"]
	box = observation["keep_out"]
	goal = target if observation["holding"] else part
	path = plan(g, goal, box) if avoid else [goal]
	nxt = path[0]
	dx, dy = toward(g, nxt)
	arrive = math.dist(g, goal) <= MAX_STEP and nxt == goal
	if observation["holding"]:
		return {"dx": dx, "dy": dy, "grip": not arrive}  # release on the step that reaches the target
	return {"dx": dx, "dy": dy, "grip": arrive}
