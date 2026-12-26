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
