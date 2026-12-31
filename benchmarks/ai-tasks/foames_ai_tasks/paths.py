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

"""Where the suite keeps its tasks, its generated datasets and its runs."""

from __future__ import annotations

import os
from pathlib import Path

SUITE_DIR = Path(__file__).resolve().parent.parent
TASKS_DIR = SUITE_DIR / "tasks"
DOCS_DIR = SUITE_DIR / "docs"


def data_dir() -> Path:
	"""Generated datasets: ``FOAMES_AI_TASKS_DATA`` or ``.data/`` next to the tasks."""
	return Path(os.environ.get("FOAMES_AI_TASKS_DATA") or SUITE_DIR / ".data")


def runs_dir() -> Path:
	return Path(os.environ.get("FOAMES_AI_TASKS_RUNS") or SUITE_DIR / "runs")
