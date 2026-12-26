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

"""Dev mean box: a box with the mean dev bounding box, centred and standing on z = 0."""

from foames_ai_tasks import media, solids

NAME = "dev-mean-box"


def make(dev_items, ctx):
	ext = [0.0, 0.0, 0.0]
	for it in dev_items:
		lo, hi = solids.bbox(media.read_points(ctx.media(it.reference["points"]), max_points=20000))
		for i in range(3):
			ext[i] += (hi[i] - lo[i]) / len(dev_items)
	pts = solids.box_with_bore(*ext, step=2.5)

	def predict(item, out_dir):
		media.write_points(out_dir / "model.xyz", pts)
		return {"model": str(out_dir / "model.xyz")}

	return predict
