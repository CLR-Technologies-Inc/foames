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

"""Degree: candidates ranked by how many known links of the query's relation point at them
(preferential attachment), ties by id."""

NAME = "degree"


def make(dev_items, ctx):
	def predict(item, out_dir):
		rel = item.input["query"]["relation"]
		deg = {}
		for _h, r, t in item.input["edges"]:
			if r == rel:
				deg[t] = deg.get(t, 0) + 1
		return {"ranking": sorted(item.input["candidates"], key=lambda c: (-deg.get(c, 0), c))}

	return predict
