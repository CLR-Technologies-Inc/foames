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

"""The result of one posting attempt, shared by ``outbox.send`` and ``actions.send``.

Its own module so ``actions`` can return an ``Outcome`` without importing ``outbox``
(which imports ``actions``).
"""

from dataclasses import dataclass


@dataclass
class Outcome:
	status: str  # Posted, Retry, Unknown or Failed
	document: str = ""
	error: str = ""
	details: list | None = None
	response: dict | None = None
	retry_after: int | None = None
