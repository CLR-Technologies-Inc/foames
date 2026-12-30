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

"""Random vectors: a seeded random 16-dimensional vector per text, the chance level of search."""

import zlib

from foames_ai_tasks.synth import Rng

NAME = "random-vectors"


def _vec(text):
	rng = Rng(zlib.crc32(text.encode()))
	return [rng.gauss() for _ in range(16)]


def make(dev_items, ctx):
	def predict(item, out_dir):
		return {
			"query_embedding": _vec(item.input["query"]),
			"passage_embeddings": [_vec(p["text"]) for p in item.input["passages"]],
		}

	return predict
