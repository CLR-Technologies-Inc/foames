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

"""Blank plate: the fixture plate on a light background, with no part and no arrow."""

from foames_ai_tasks import draw, media

NAME = "blank-plate"


def make(dev_items, ctx):
	img = media.Image.new(64, 64, 3, (235, 235, 235))
	draw.fill_rect(img, 6, 6, 52, 52, (170, 170, 175))

	def predict(item, out_dir):
		media.write_png(out_dir / "image.png", img)
		return {"image": str(out_dir / "image.png")}

	return predict
