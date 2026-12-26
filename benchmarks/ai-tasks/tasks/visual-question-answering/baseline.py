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

"""Dev majority answer: yes/no questions get the dev majority yes/no answer; count questions
get the dev majority count."""

from foames_ai_tasks.taskkit import most_common

NAME = "dev-majority-answer"


def make(dev_items, ctx):
	by_kind = {}
	for it in dev_items:
		by_kind.setdefault(it.input["question"].startswith("How many"), []).append(it.reference["answer"])
	best = {k: most_common(v) for k, v in by_kind.items()}
	return lambda item, out_dir: {"answer": best[item.input["question"].startswith("How many")]}
