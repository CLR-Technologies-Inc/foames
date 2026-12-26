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

"""Spoken notes mixed with machine noise (input) and the clean speech (target)."""

from foames_ai_tasks import audio as A
from foames_ai_tasks.synth import Rng


def generate(seed, ctx):
	rng = Rng(seed)
	rows = []
	for s, count in (("dev", 24), ("test", 36)):
		for k in range(1, count + 1):
			text, _ = A.operator_note(rng)
			clean = [0.0] * int(0.2 * A.RATE) + ctx.speak(text, A.RATE) + [0.0] * int(0.2 * A.RATE)
			snr = rng.uniform(0, 10)
			noisy = A.mix_at_snr(clean, A.shop_noise(rng, len(clean)), snr)
			iid = f"a2a-{s}-{k:03d}"
			rows.append(
				{
					"id": iid,
					"split": s,
					"group": f"recording-{s}-{k:03d}",
					"input": {"audio": ctx.wav(f"media/{iid}.wav", noisy, A.RATE)},
					"reference": {"audio": ctx.wav(f"reference-audio/{iid}.wav", clean, A.RATE)},
					"meta": {"snr_db": round(snr, 1)},
				}
			)
	return rows
