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

"""Token Jaccard: the share of lower-cased words the two reports have in common."""

NAME = "token-jaccard"


def make(dev_items, ctx):
	def predict(item, out_dir):
		a = set(item.input["text_a"].lower().replace(",", " ").replace(":", " ").split())
		b = set(item.input["text_b"].lower().replace(",", " ").replace(":", " ").split())
		return {"score": len(a & b) / len(a | b) if a | b else 0.0}

	return predict
