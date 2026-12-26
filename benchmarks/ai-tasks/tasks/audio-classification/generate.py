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

"""Two-second machine sound clips: normal, or with a bearing, imbalance or loose-part fault."""

from foames_ai_tasks import audio as A
from foames_ai_tasks.synth import Rng, split_by_group

LABELS = ["bearing fault", "imbalance", "loose part", "normal"]
WEIGHTS = [1, 1, 1, 3]


def clip(rng, label, n):
	f0 = rng.uniform(45, 110)
	base = A.hum(rng, n, A.RATE, base_hz=f0, level=0.12)
	if label == "bearing fault":
		base = A.add(
			base,
			A.impulses(
				rng,
				n,
				A.RATE,
				period_s=1 / rng.uniform(70, 160),
				level=rng.uniform(0.04, 0.1),
				ring_hz=rng.uniform(2000, 3200),
			),
		)
	elif label == "imbalance":
		base = A.modulate(base, A.RATE, hz=f0 / rng.uniform(1.8, 2.2), depth=rng.uniform(0.35, 0.6))
	elif label == "loose part":
		base = A.add(base, A.bursts(rng, n, A.RATE, per_s=rng.uniform(6, 14), level=rng.uniform(0.08, 0.15)))
	# every clip, fault or not, carries some plant background
	background = A.bursts(rng, n, A.RATE, per_s=rng.uniform(0.2, 1.0), level=0.05)
	return A.clip(A.add(base, background))


def generate(seed, ctx):
	rng = Rng(seed)
	machines = [f"PUMP-{k:02d}" for k in range(1, 13)] + [f"FAN-{k:02d}" for k in range(1, 13)]
	split = split_by_group(machines, rng, test_fraction=0.6)
	rows = []
	for s, n in (("dev", 32), ("test", 48)):
		pool = [m for m in machines if split[m] == s]
		for k in range(1, n + 1):
			label = LABELS[k - 1] if k <= len(LABELS) else rng.weighted(LABELS, WEIGHTS)
			iid = f"ac-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": rng.choice(pool),
					"input": {
						"audio": ctx.wav(f"media/{iid}.wav", clip(rng, label, 2 * A.RATE), A.RATE),
						"labels": list(LABELS),
					},
					"reference": label,
				}
			)
	return rows
