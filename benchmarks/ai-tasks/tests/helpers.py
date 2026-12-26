"""Shared test setup: make the package importable when the tests run from any directory."""

import sys
from pathlib import Path

SUITE = Path(__file__).resolve().parents[1]
if str(SUITE) not in sys.path:
	sys.path.insert(0, str(SUITE))
