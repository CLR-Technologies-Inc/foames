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

"""Single beep: one 0.5 s, 880 Hz beep, whatever the brief."""

from foames_ai_tasks import genkit, media

NAME = "single-beep"


def make(dev_items, ctx):
	samples = genkit.tone(8000 // 2, 8000, 880.0)

	def predict(item, out_dir):
		media.write_wav(out_dir / "alert.wav", samples, 8000)
		return {"audio": str(out_dir / "alert.wav")}

	return predict
