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

"""Dev majority answer: if most dev clips have no skipped step, answer none; otherwise name the
instruction position skipped most often in dev."""

from foames_ai_tasks.taskkit import most_common

NAME = "dev-majority-answer"


def make(dev_items, ctx):
	positions = [
		it.input["steps"].index(it.reference["answer"]) if it.reference["answer"] != "none" else -1
		for it in dev_items
	]
	pos = most_common(positions)
	return lambda item, out_dir: {"answer": "none" if pos == -1 else item.input["steps"][pos]}
