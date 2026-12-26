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

"""Fixed disk: a disk around the prompt point whose area is the mean dev part area."""

import math

from foames_ai_tasks import media
from foames_ai_tasks.taskkit import read_mask, write_mask

NAME = "fixed-disk"


def make(dev_items, ctx):
	areas = [sum(read_mask(ctx.media(i.reference["mask"]))) for i in dev_items]
	r = math.sqrt(sum(areas) / len(areas) / math.pi)

	def predict(item, out_dir):
		img = media.read_png(item.input["image"])
		px, py = item.input["point"]
		bits = [
			1 if (x - px) ** 2 + (y - py) ** 2 <= r * r else 0
			for y in range(img.height)
			for x in range(img.width)
		]
		return {"mask": write_mask(out_dir / "mask.png", bits, img.width, img.height)}

	return predict
