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

"""Dev most common text: every label is read as the dev label text closest to all others
(the dev text with the lowest total character edit distance to the rest)."""

from foames_ai_tasks import metrics as M

NAME = "dev-most-common-text"


def make(dev_items, ctx):
	texts = sorted({i.reference for i in dev_items})
	chars = {t: M.cer_chars(t) for t in texts}
	best = min(texts, key=lambda t: (sum(M.edit_distance(chars[t], chars[u]) for u in texts), t))
	return lambda item, out_dir: {"text": best}
