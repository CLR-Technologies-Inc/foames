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

"""Dev mean box: a solid box with the mean dev X, Y and Z extents and no bore."""

from foames_ai_tasks import media, solids

NAME = "dev-mean-box"


def make(dev_items, ctx):
	dims = [sum(i.reference["dims"][k] for i in dev_items) / len(dev_items) for k in "xyz"]
	pts = solids.box_with_bore(*dims)

	def predict(item, out_dir):
		media.write_points(out_dir / "model.xyz", pts)
		return {"model": str(out_dir / "model.xyz")}

	return predict
