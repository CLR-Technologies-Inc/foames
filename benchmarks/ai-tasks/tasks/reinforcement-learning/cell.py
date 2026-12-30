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

"""The job-sequencing cell shared by the generator, scorer and baseline (one machine, setup
time on a change of part family, weighted tardiness)."""

from itertools import permutations


def setup(prev_family, family, setup_min):
	return 0 if prev_family in (None, family) else setup_min


def schedule_return(jobs, order, setup_min):
	"""Return (minus total weighted tardiness) of running ``order`` (job ids) from time 0."""
	by_id = {j["id"]: j for j in jobs}
	t, last, total = 0, None, 0.0
	for jid in order:
		j = by_id[jid]
		t += setup(last, j["family"], setup_min) + j["minutes"]
		last = j["family"]
		total -= j["weight"] * max(0, t - j["due"])
	return total


def best_order(jobs, setup_min):
	best, best_ret = None, None
	for order in permutations(sorted(j["id"] for j in jobs)):
		r = schedule_return(jobs, order, setup_min)
		if best_ret is None or r > best_ret:
			best, best_ret = list(order), r
	return best, best_ret


def edd_order(jobs):
	return [j["id"] for j in sorted(jobs, key=lambda j: (j["due"], j["id"]))]


class Cell:
	def __init__(self, config):
		self.jobs = {j["id"]: j for j in config["jobs"]}
		self.setup_min = config["setup_minutes"]
		self.time = 0
		self.last = None
		self.order: list[str] = []
		self.ret = 0.0

	@property
	def done(self):
		return len(self.order) == len(self.jobs)

	def observe(self):
		return {
			"time": self.time,
			"last_family": self.last,
			"remaining": sorted(set(self.jobs) - set(self.order)),
			"return_so_far": self.ret,
		}

	def step(self, action):
		from foames_ai_tasks.scoring import Malformed

		jid = action.get("job") if isinstance(action, dict) else None
		if jid not in self.jobs or jid in self.order:
			raise Malformed(f"job {jid!r} is not waiting")
		j = self.jobs[jid]
		self.time += setup(self.last, j["family"], self.setup_min) + j["minutes"]
		self.last = j["family"]
		self.order.append(jid)
		reward = -j["weight"] * max(0, self.time - j["due"])
		self.ret += reward
		return reward
