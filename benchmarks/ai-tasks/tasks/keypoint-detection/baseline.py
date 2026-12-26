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

"""Dev mean positions: each keypoint is placed at its mean position over the dev photos."""

NAME = "dev-mean-positions"


def make(dev_items, ctx):
	sums = {}
	for it in dev_items:
		for k in it.reference["keypoints"]:
			s = sums.setdefault(k["name"], [0.0, 0.0, 0])
			s[0] += k["x"]
			s[1] += k["y"]
			s[2] += 1
	means = {n: (x / c, y / c) for n, (x, y, c) in sums.items()}
	return lambda item, out_dir: {
		"keypoints": [
			{"name": n, "x": means[n][0], "y": means[n][1]} for n in item.input["names"] if n in means
		]
	}
