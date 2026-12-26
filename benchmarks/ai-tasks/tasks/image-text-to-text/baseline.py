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

"""Dev majority answer: each question gets the answer seen most often for the same question
wording in dev (or the overall dev majority answer for a wording not seen in dev)."""

from foames_ai_tasks.taskkit import most_common

NAME = "dev-majority-answer"


def make(dev_items, ctx):
	by_q = {}
	for it in dev_items:
		by_q.setdefault(it.input["question"], []).append(it.reference["answer"])
	best = {q: most_common(a) for q, a in by_q.items()}
	fallback = most_common([it.reference["answer"] for it in dev_items])
	return lambda item, out_dir: {"answer": best.get(item.input["question"], fallback)}
