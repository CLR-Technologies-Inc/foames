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

"""First setting: the first number and unit that appears in the procedure's steps."""

import re

NAME = "first-setting"
_STEP_NUMBER = re.compile(r"(?m)^\d+\.\s+")
_VALUE = re.compile(r"\b(\d+(?:\.\d+)?)\s+([A-Za-z%]+(?:/[A-Za-z]+)?)")


def make(dev_items, ctx):
	def predict(item, out_dir):
		m = _VALUE.search(_STEP_NUMBER.sub("", item.input["procedure"]))
		return {"answer": f"{m.group(1)} {m.group(2)}" if m else ""}

	return predict
