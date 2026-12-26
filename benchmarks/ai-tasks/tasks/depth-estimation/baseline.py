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

"""Dev mean depth: every photo gets the pixel-wise mean of the dev depth maps."""

NAME = "dev-mean-depth"


def make(dev_items, ctx):
	maps = [i.reference["depth"] for i in dev_items]
	rows, cols = len(maps[0]), len(maps[0][0])
	avg = [[sum(m[y][x] for m in maps) / len(maps) for x in range(cols)] for y in range(rows)]
	return lambda item, out_dir: {"depth": avg}
