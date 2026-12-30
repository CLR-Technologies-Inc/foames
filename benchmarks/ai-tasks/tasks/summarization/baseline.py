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

"""Lead-3: the first three log entries written out as sentences."""

NAME = "lead-3"


def make(dev_items, ctx):
	def predict(item, out_dir):
		parts = [
			f"At {e['start']} {e['machine']} stopped for {e['minutes']} minutes ({e['reason']})."
			for e in item.input["events"][:3]
		]
		return {"summary": " ".join(parts)}

	return predict
