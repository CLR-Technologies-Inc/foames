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

"""Simulation run lifecycle helpers. Pure: no Frappe imports.

Mirrors the provider's state machine (`bridges/openfoam/foames_openfoam/
lifecycle.py`) closely enough for the DocType to reject illegal local
transitions; the provider remains the authority on actual run state.
"""

from __future__ import annotations

RUN_STATES = ("draft", "queued", "running", "succeeded", "failed", "cancelled", "timed_out")
TERMINAL_STATES = ("succeeded", "failed", "cancelled", "timed_out")
ACTIVE_STATES = ("queued", "running")

_ALLOWED = {
	"draft": {"queued", "cancelled"},
	"queued": {"running", "cancelled", "failed"},
	"running": {"succeeded", "failed", "cancelled", "timed_out"},
}


class TransitionError(Exception):
	pass


def transition(current: str, target: str) -> str:
	if current not in RUN_STATES:
		raise TransitionError(f"unknown state {current!r}")
	if target not in RUN_STATES:
		raise TransitionError(f"unknown state {target!r}")
	if current in TERMINAL_STATES:
		raise TransitionError(f"run is already terminal ({current}); cannot move to {target}")
	if target not in _ALLOWED.get(current, set()):
		raise TransitionError(f"cannot move a run from {current} to {target}")
	return target


def is_terminal(status: str) -> bool:
	return status in TERMINAL_STATES


def epoch_to_datetime(value):
	"""Provider epoch seconds -> naive datetime for Datetime fields; None passes through."""
	from datetime import datetime

	if value in (None, ""):
		return None
	try:
		return datetime.fromtimestamp(float(value))
	except (TypeError, ValueError, OSError):
		return None


def evidence_status(run_status: str) -> str:
	"""How a finished run may be used as validation evidence.

	Only `succeeded` runs are candidates at all, and even then they stay
	*unapproved*: a person reviews them against the Validation Protocol's
	acceptance criteria. Everything else is not evidence.
	"""
	return "Candidate" if run_status == "succeeded" else "Not evidence"
