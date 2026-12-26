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

"""All background: an empty mask (no defect pixels) of the photo's size."""

from foames_ai_tasks import media
from foames_ai_tasks.taskkit import write_mask

NAME = "all-background"


def make(dev_items, ctx):
	def predict(item, out_dir):
		img = media.read_png(item.input["image"])
		return {
			"mask": write_mask(out_dir / "mask.png", [0] * (img.width * img.height), img.width, img.height)
		}

	return predict
