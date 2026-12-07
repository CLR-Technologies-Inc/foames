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

"""Deviations, concessions and CAPA. No Frappe dependency.

Known quality-system practice (ISO 9001 clauses 8.7 and 10.2, ICH Q10 section 3.2.2, 21 CFR 211.192
and 820.100, EU GMP Chapter 1 and Annex 15 section 3):

- A **deviation** is a departure from an approved instruction, specification or protocol found after
  the fact. It is classified by its potential impact (minor, major, critical), investigated, given an
  impact assessment and a disposition, and closed by someone other than the person who raised or
  investigated it. A major or critical one needs a root cause and a CAPA, or a written reason why no
  CAPA is needed.
- A **concession** (a planned deviation, a waiver) is approved before the departure happens and is
  bounded: it applies to a stated scope, between two dates and, when it says so, up to a quantity.
  Using it outside those bounds is itself a deviation.
- A **CAPA** (corrective and preventive action) removes the cause of a problem, or of a potential
  one. It is closed only after its effectiveness was checked, by someone other than its owner.

The rules here are what a reviewer would otherwise have to check by hand, so open items can be
listed, aged and trended in one place instead of being found one result row at a time.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

MINOR, MAJOR, CRITICAL = "Minor", "Major", "Critical"
CLASSIFICATIONS = (MINOR, MAJOR, CRITICAL)
# days from discovery to closure, unless the record sets its own due date
DEFAULT_DUE_DAYS = {MINOR: 30, MAJOR: 30, CRITICAL: 15}

OPEN, INVESTIGATING, PENDING_APPROVAL, CLOSED, CANCELLED = (
	"Open",
	"Under Investigation",
	"Pending Approval",
	"Closed",
	"Cancelled",
)
DEVIATION_STATUSES = (OPEN, INVESTIGATING, PENDING_APPROVAL, CLOSED, CANCELLED)
DEVIATION_FINAL = (CLOSED, CANCELLED)
DEVIATION_TRANSITIONS = {
	OPEN: (INVESTIGATING, PENDING_APPROVAL, CANCELLED),
	INVESTIGATING: (OPEN, PENDING_APPROVAL, CANCELLED),
	PENDING_APPROVAL: (INVESTIGATING, CLOSED, CANCELLED),
	CLOSED: (),
	CANCELLED: (),
}

CATEGORIES = (
	"Equipment",
	"Process",
	"Material",
	"Method or Procedure",
	"Documentation",
	"Environment or Facility",
	"Computerized System",
	"Personnel",
	"Validation",
	"Other",
)

ACCEPT, ACCEPT_CONDITIONS, REWORK, REJECT = (
	"Accept: no impact",
	"Accept with conditions",
	"Rework or repeat",
	"Reject",
)
DISPOSITIONS = (ACCEPT, ACCEPT_CONDITIONS, REWORK, REJECT)

DEFAULT_RECURRENCE_COUNT = 3
DEFAULT_RECURRENCE_DAYS = 90
DEFAULT_EXPIRING_DAYS = 7
DEFAULT_EFFECTIVENESS_DAYS = 90


def _day(value) -> date | None:
	if value in (None, ""):
		return None
	if isinstance(value, datetime):
		return value.date()
	if isinstance(value, date):
		return value
	return date.fromisoformat(str(value)[:10])


def _text(value) -> str:
	return (value or "").strip()


# -------------------------------------------------------------------- deviations


def due_date(classification: str, discovered_on, due_on=None) -> date | None:
	"""The date a deviation should be closed by: its own due date, or discovery plus the default for
	its classification."""
	if due_on:
		return _day(due_on)
	found = _day(discovered_on)
	if found is None:
		return None
	return found + timedelta(days=DEFAULT_DUE_DAYS.get(classification, DEFAULT_DUE_DAYS[MINOR]))


def transition_problem(old: str | None, new: str) -> str | None:
	"""Why a deviation may not move from `old` to `new`, or None."""
	if new not in DEVIATION_STATUSES:
		return f"unknown status {new!r}"
	if not old or old == new:
		return None
	if new not in DEVIATION_TRANSITIONS.get(old, ()):
		return f"a deviation cannot go from {old} to {new}"
	return None


def needs_capa(classification: str) -> bool:
	return classification in (MAJOR, CRITICAL)


def closure_problems(deviation: dict, approver: str) -> list[str]:
	"""What stops a deviation from being closed by `approver`.

	`deviation`: classification, description, impact_assessment, disposition, root_cause, capa,
	no_capa_reason, raised_by, investigator, conditions (for an acceptance with conditions)."""
	problems = []
	classification = deviation.get("classification")
	if classification not in CLASSIFICATIONS:
		problems.append("Set the classification (Minor, Major or Critical)")
	if not _text(deviation.get("description")):
		problems.append("Describe what departed from what")
	if not _text(deviation.get("impact_assessment")):
		problems.append("Write the impact assessment")
	disposition = deviation.get("disposition")
	if disposition not in DISPOSITIONS:
		problems.append("Choose a disposition")
	elif disposition == ACCEPT_CONDITIONS and not _text(deviation.get("conditions")):
		problems.append("An acceptance with conditions needs the conditions written down")
	if needs_capa(classification):  # skipcq: TYP-050
		if not _text(deviation.get("root_cause")):
			problems.append(f"A {classification.lower()} deviation needs a root cause")
		if not deviation.get("capa") and not _text(deviation.get("no_capa_reason")):
			problems.append(
				f"A {classification.lower()} deviation needs a CAPA, or a reason why none is needed"
			)
	if approver and approver in {deviation.get("raised_by"), deviation.get("investigator")} - {None, ""}:
		problems.append("The person who raised or investigated a deviation cannot also close it")
	return problems


def age_days(discovered_on, today, closed_on=None) -> int | None:
	start = _day(discovered_on)
	if start is None:
		return None
	end = _day(closed_on) or _day(today)
	return max((end - start).days, 0)  # skipcq: TYP-052


def is_overdue(deviation: dict, today) -> bool:
	if deviation.get("status") in DEVIATION_FINAL:
		return False
	due = due_date(
		deviation.get("classification"), deviation.get("discovered_on"), deviation.get("due_on")
	)  # skipcq: TYP-050
	return bool(due and due < _day(today))  # skipcq: TYP-052


def age_bucket(days: int | None) -> str:
	if days is None:
		return "Unknown"
	if days <= 7:
		return "0-7 days"
	if days <= 30:
		return "8-30 days"
	if days <= 90:
		return "31-90 days"
	return "Over 90 days"


def subject_of(deviation: dict) -> str | None:
	"""What a deviation happened to, for trending: its machine, else its process, else its source."""
	if deviation.get("machine"):
		return f"Machine {deviation['machine']}"
	if _text(deviation.get("process_name")):
		return f"Process {_text(deviation['process_name'])}"
	if deviation.get("source_doctype") and deviation.get("source_name"):
		return f"{deviation['source_doctype']} {deviation['source_name']}"
	return None


def recurrences(
	deviations: list[dict],
	today,
	window_days: int = DEFAULT_RECURRENCE_DAYS,
	threshold: int = DEFAULT_RECURRENCE_COUNT,
) -> list[dict]:
	"""Subjects with `threshold` or more deviations of the same category discovered in the last
	`window_days` (cancelled ones left out): {"subject", "category", "count", "deviations"}."""
	since = _day(today) - timedelta(days=window_days)  # skipcq: TYP-052
	groups: dict[tuple, list] = {}
	for d in deviations:
		if d.get("status") == CANCELLED:
			continue
		found = _day(d.get("discovered_on"))
		subject = subject_of(d)
		if found is None or found < since or not subject:  # skipcq: TYP-052
			continue
		groups.setdefault((subject, d.get("category") or "Other"), []).append(d.get("name"))
	return [
		{"subject": s, "category": c, "count": len(names), "deviations": sorted(names)}
		for (s, c), names in sorted(groups.items())
		if len(names) >= threshold
	]


def summary(deviations: list[dict], today) -> dict:
	"""Counts for a review board: open by classification, status and age, overdue, closed in the
	last 30 days, and the median days to close over those."""
	today = _day(today)
	out: dict[str, Any] = {
		"open": 0,
		"overdue": 0,
		"by_classification": {c: 0 for c in CLASSIFICATIONS},
		"by_status": {s: 0 for s in DEVIATION_STATUSES if s not in DEVIATION_FINAL},
		"by_age": {b: 0 for b in ("0-7 days", "8-30 days", "31-90 days", "Over 90 days")},
		"closed_last_30_days": 0,
		"median_days_to_close": None,
	}
	closing = []
	for d in deviations:
		status = d.get("status")
		if status == CLOSED:
			closed = _day(d.get("closed_on"))
			if closed and (today - closed).days <= 30:
				out["closed_last_30_days"] += 1  # skipcq: TYP-052
				days = age_days(d.get("discovered_on"), today, closed)
				if days is not None:
					closing.append(days)
			continue
		if status == CANCELLED:
			continue
		out["open"] += 1  # skipcq: TYP-052
		if d.get("classification") in out["by_classification"]:  # skipcq: TYP-052
			out["by_classification"][d["classification"]] += 1
		if status in out["by_status"]:  # skipcq: TYP-052
			out["by_status"][status] += 1
		bucket = age_bucket(age_days(d.get("discovered_on"), today))
		if bucket in out["by_age"]:  # skipcq: TYP-052
			out["by_age"][bucket] += 1
		if is_overdue(d, today):
			out["overdue"] += 1  # skipcq: TYP-052
	if closing:
		closing.sort()
		mid = len(closing) // 2
		out["median_days_to_close"] = (
			closing[mid] if len(closing) % 2 else (closing[mid - 1] + closing[mid]) / 2
		)
	return out


def classification_for_result(critical: bool, disposition: str | None) -> str:
	"""The starting classification of a deviation raised from a failed validation result: critical
	criteria are Critical, a rejected deviation is Major, an accepted one Minor. People can change it."""
	if critical:
		return CRITICAL
	if disposition and disposition.startswith("Rejected"):
		return MAJOR
	return MINOR


# -------------------------------------------------------------------- concessions

DRAFT, SCHEDULED, ACTIVE, EXPIRED, EXHAUSTED, WITHDRAWN = (
	"Draft",
	"Scheduled",
	"Active",
	"Expired",
	"Exhausted",
	"Withdrawn",
)


def _num(value) -> float | None:
	if value in (None, ""):
		return None
	return float(value)


def concession_status(concession: dict, today) -> str:
	"""Draft until approved; then Withdrawn, Scheduled (before its start), Expired (after its end),
	Exhausted (its quantity used up) or Active.

	`concession`: approved (bool), withdrawn (bool), valid_from, valid_until, limit_quantity (bool),
	quantity_limit, quantity_used."""
	today = _day(today)
	if not concession.get("approved"):
		return DRAFT
	if concession.get("withdrawn"):
		return WITHDRAWN
	start, end = _day(concession.get("valid_from")), _day(concession.get("valid_until"))
	if start and today < start:
		return SCHEDULED
	if end and today > end:
		return EXPIRED
	if concession.get("limit_quantity"):
		limit, used = (
			_num(concession.get("quantity_limit")) or 0.0,
			_num(concession.get("quantity_used")) or 0.0,
		)
		if used >= limit:
			return EXHAUSTED
	return ACTIVE


def concession_problems(concession: dict) -> list[str]:
	"""What is wrong with a concession's own definition (checked before approval)."""
	problems = []
	if not _text(concession.get("scope")):
		problems.append("State the scope: what the concession covers")
	if not _text(concession.get("requirement")):
		problems.append("Name the requirement being departed from")
	if not _text(concession.get("justification")):
		problems.append("Give the justification and the risk assessment")
	start, end = _day(concession.get("valid_from")), _day(concession.get("valid_until"))
	if not start or not end:
		problems.append("A concession needs a start and an end date")
	elif end < start:
		problems.append("The end date is before the start date")
	if concession.get("limit_quantity"):
		limit = _num(concession.get("quantity_limit"))
		if limit is None or limit <= 0:
			problems.append("A quantity limit must be greater than zero")
	return problems


def use_problem(concession: dict, quantity: float, today) -> str | None:
	"""Why `quantity` may not be recorded against a concession today, or None. A use outside the
	concession's dates or beyond its quantity is not covered by it and needs a deviation instead."""
	if quantity is None or float(quantity) <= 0:
		return "The quantity must be greater than zero"
	status = concession_status(concession, today)
	if status != ACTIVE:
		return f"The concession is {status}; this use is not covered and needs a deviation"
	if concession.get("limit_quantity"):
		limit = _num(concession.get("quantity_limit")) or 0.0
		used = _num(concession.get("quantity_used")) or 0.0
		if used + float(quantity) > limit:
			return (
				f"{used + float(quantity):g} would exceed the limit of {limit:g}; only {limit - used:g} "
				"remains, and the rest needs a deviation"
			)
	return None


# -------------------------------------------------------------------------- CAPA

CAPA_OPEN, CAPA_IN_PROGRESS, CAPA_IMPLEMENTED, CAPA_CLOSED, CAPA_CANCELLED = (
	"Open",
	"In Progress",
	"Implemented",
	"Closed",
	"Cancelled",
)
CAPA_STATUSES = (CAPA_OPEN, CAPA_IN_PROGRESS, CAPA_IMPLEMENTED, CAPA_CLOSED, CAPA_CANCELLED)
EFFECTIVE, NOT_EFFECTIVE = "Effective", "Not Effective"


def effectiveness_due(implemented_on, days: int | None = None, due_on=None) -> date | None:
	if due_on:
		return _day(due_on)
	done = _day(implemented_on)
	if done is None:
		return None
	return done + timedelta(days=int(days or DEFAULT_EFFECTIVENESS_DAYS))


def capa_status(capa: dict) -> str:
	"""The status that follows from a CAPA's fields: Cancelled stays; Closed once its effectiveness
	was checked and found Effective; Implemented once implemented; In Progress once anyone started
	it; else Open. A check found Not Effective sends it back to In Progress."""
	if capa.get("status") == CAPA_CANCELLED:
		return CAPA_CANCELLED
	result = capa.get("effectiveness_result")
	if capa.get("implemented_on") and result == EFFECTIVE:
		return CAPA_CLOSED
	if capa.get("implemented_on") and result != NOT_EFFECTIVE:
		return CAPA_IMPLEMENTED
	if _text(capa.get("action_taken")) or result == NOT_EFFECTIVE or capa.get("status") == CAPA_IN_PROGRESS:
		return CAPA_IN_PROGRESS
	return CAPA_OPEN


def capa_problems(capa: dict) -> list[str]:
	"""What is inconsistent on a CAPA as saved."""
	problems = []
	if not _text(capa.get("action_plan")):
		problems.append("Write the action plan")
	if capa.get("implemented_on") and not _text(capa.get("action_taken")):
		problems.append("Record the action taken before marking the CAPA implemented")
	if capa.get("effectiveness_result"):
		if not capa.get("implemented_on"):
			problems.append("Effectiveness can be checked only after the CAPA is implemented")
		if not _text(capa.get("effectiveness_evidence")):
			problems.append("Record the evidence for the effectiveness check")
		checker = capa.get("effectiveness_checked_by")
		if not checker:
			problems.append("Name who checked the effectiveness")
		elif checker == capa.get("owner"):
			problems.append("The owner of a CAPA cannot check its own effectiveness")
	return problems


# ---------------------------------------------------------------------- findings


def findings(
	deviations: list[dict],
	concessions: list[dict],
	capas: list[dict],
	today,
	expiring_days: int = DEFAULT_EXPIRING_DAYS,
	recurrence_days: int = DEFAULT_RECURRENCE_DAYS,
	recurrence_count: int = DEFAULT_RECURRENCE_COUNT,
) -> list[dict]:
	"""Agent Suggestion dicts: overdue deviations, recurring deviations, concessions that expire soon,
	are used up or expired while still marked in use, overdue CAPAs and effectiveness checks due."""
	today = _day(today)
	out = []

	def add(rule, severity, title, text, doctype, name, evidence):
		out.append(
			{
				"rule_key": rule,
				"category": "Quality",
				"severity": severity,
				"title": title,
				"suggestion": text,
				"reference_doctype": doctype,
				"reference_name": name,
				"evidence": {k: (str(v) if isinstance(v, date) else v) for k, v in evidence.items()},
			}
		)

	for d in deviations:
		if not is_overdue(d, today):
			continue
		due = due_date(d.get("classification"), d.get("discovered_on"), d.get("due_on"))  # skipcq: TYP-050
		add(
			f"deviation:overdue:{d['name']}",
			"Critical" if d.get("classification") == CRITICAL else "Warning",
			f"{d.get('classification')} deviation {d['name']} is past its due date",
			f"Deviation {d['name']} ({d.get('title') or ''}) was due by {due} and is still "
			f"{d.get('status')}. Finish the investigation and close it, or record a new due date and why.",
			"Deviation",
			d["name"],
			{"status": d.get("status"), "due": due, "classification": d.get("classification")},
		)
	for r in recurrences(deviations, today, recurrence_days, recurrence_count):
		add(
			f"deviation:recurring:{r['subject']}:{r['category']}",
			"Warning",
			f"{r['count']} {r['category'].lower()} deviations on {r['subject']} in {recurrence_days} days",
			f"{r['subject']} had {r['count']} {r['category'].lower()} deviations in the last "
			f"{recurrence_days} days ({', '.join(r['deviations'])}). Look for a common cause and open a CAPA.",
			"Deviation",
			r["deviations"][-1],
			r,
		)
	for c in concessions:
		status = concession_status(c, today)
		end = _day(c.get("valid_until"))
		if status == ACTIVE and end and (end - today).days <= expiring_days:
			add(
				f"concession:expiring:{c['name']}",
				"Info",
				f"Concession {c['name']} ends on {end}",
				f"Concession {c['name']} ({c.get('title') or ''}) ends on {end}. Return to the approved "
				"requirement by then, or have a new concession approved.",
				"Concession",
				c["name"],
				{"status": status, "valid_until": end},
			)
		elif status == EXHAUSTED:
			add(
				f"concession:exhausted:{c['name']}",
				"Warning",
				f"Concession {c['name']} is used up",
				f"Concession {c['name']} has used its whole quantity ({c.get('quantity_used')} of "
				f"{c.get('quantity_limit')}). Further use is not covered; raise a deviation if it continues.",
				"Concession",
				c["name"],
				{"status": status, "used": c.get("quantity_used"), "limit": c.get("quantity_limit")},
			)
		elif status == EXPIRED and c.get("in_use"):
			add(
				f"concession:expired:{c['name']}",
				"Warning",
				f"Concession {c['name']} expired on {end} but is still marked in use",
				f"Concession {c['name']} expired on {end}. Withdraw it, or raise a deviation for any use since.",
				"Concession",
				c["name"],
				{"status": status, "valid_until": end},
			)
	for capa in capas:
		status = capa_status(capa)
		if status in (CAPA_CLOSED, CAPA_CANCELLED):
			continue
		due = _day(capa.get("due_on"))
		if status in (CAPA_OPEN, CAPA_IN_PROGRESS) and due and due < today:
			add(
				f"capa:overdue:{capa['name']}",
				"Warning",
				f"CAPA {capa['name']} is past its due date",
				f"CAPA {capa['name']} ({capa.get('title') or ''}) was due by {due} and is {status}.",
				"CAPA",
				capa["name"],
				{"status": status, "due_on": due},
			)
		check = effectiveness_due(capa.get("implemented_on"), due_on=capa.get("effectiveness_due"))
		if status == CAPA_IMPLEMENTED and check and check <= today:
			add(
				f"capa:effectiveness:{capa['name']}",
				"Info",
				f"Check the effectiveness of CAPA {capa['name']}",
				f"CAPA {capa['name']} was implemented on {capa.get('implemented_on')}; its effectiveness "
				f"check was due on {check}. Someone other than its owner records the result.",
				"CAPA",
				capa["name"],
				{"implemented_on": capa.get("implemented_on"), "effectiveness_due": check},
			)
	return out
