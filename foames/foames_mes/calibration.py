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

"""Calibration of measuring instruments and the equipment register. No Frappe dependency.

Known metrology practice (ISO 9001 clause 7.1.5, ISO 10012, ISO/IEC 17025, 21 CFR 211.68 and
820.72, EU GMP Chapter 3): every instrument whose readings decide quality is identified, calibrated
against standards traceable to national or international standards at a set interval, and its status
is visible before it is used. Each point is read **as found** (before any adjustment) and, if it was
adjusted, **as left**. An as-found reading outside tolerance means the instrument may have measured
wrongly since its last good calibration, so the effect on what it measured is assessed.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

PASS, FAIL, PENDING = "Pass", "Fail", "Pending"
# record results
IN_TOLERANCE = "In Tolerance"
ADJUSTED = "Adjusted to Tolerance"  # out as found, in as left
OUT_AS_FOUND = "Out of Tolerance as Found"  # out as found and still out, or not adjusted
FAILED = "Failed"  # out as left
INCOMPLETE = "Incomplete"

# instrument status
CALIBRATED, DUE_SOON, OVERDUE, NOT_CALIBRATED, OUT_OF_TOLERANCE, OUT_OF_SERVICE = (
	"Calibrated",
	"Due Soon",
	"Overdue",
	"Not Calibrated",
	"Out of Tolerance",
	"Out of Service",
)
DEFAULT_DUE_SOON_DAYS = 14


def _num(value) -> float | None:
	if value is None:
		return None
	if isinstance(value, str):
		value = value.strip()
		if not value:
			return None
	return float(value)


def _day(value) -> date | None:
	if value in (None, ""):
		return None
	if isinstance(value, datetime):
		return value.date()
	if isinstance(value, date):
		return value
	return date.fromisoformat(str(value)[:10])


def allowed_error(tolerance, tolerance_type: str, span: float | None = None, nominal: float | None = None):
	"""The largest error a point may show. `tolerance_type`: Absolute (in the unit), Percent of Span or
	Percent of Reading."""
	tol = _num(tolerance)
	if tol is None or tol < 0:
		raise ValueError("a tolerance of zero or more is needed")
	if tolerance_type in (None, "", "Absolute"):
		return tol
	if tolerance_type == "Percent of Span":
		if not span:
			raise ValueError("a percent-of-span tolerance needs the instrument's range")
		return abs(span) * tol / 100.0
	if tolerance_type == "Percent of Reading":
		if nominal is None:
			raise ValueError("a percent-of-reading tolerance needs the nominal value")
		return abs(nominal) * tol / 100.0
	raise ValueError(f"unknown tolerance type {tolerance_type!r}")


def judge_point(point: dict, tolerance, tolerance_type="Absolute", span=None) -> dict:
	"""One calibration point: {nominal, as_found, as_left}. Returns {as_found_error, as_left_error,
	allowed, as_found_result, as_left_result}; a result is Pending while its reading is missing,
	and as_left falls back to as_found when the instrument was not adjusted."""
	nominal = _num(point.get("nominal"))
	if nominal is None:
		raise ValueError("each point needs its nominal (reference) value")
	allowed = allowed_error(tolerance, tolerance_type, span, nominal)
	out = {"allowed": allowed}
	for key in ("as_found", "as_left"):
		reading = _num(point.get(key))
		if reading is None and key == "as_left":
			reading = _num(point.get("as_found"))
		if reading is None:
			out[f"{key}_error"], out[f"{key}_result"] = None, PENDING
			continue
		error = reading - nominal
		out[f"{key}_error"] = error
		out[f"{key}_result"] = PASS if abs(error) <= allowed + 1e-12 else FAIL
	return out


def record_result(points: list[dict]) -> str:
	"""The result of a calibration from its judged points."""
	if not points or any(p["as_found_result"] == PENDING for p in points):
		return INCOMPLETE
	found_ok = all(p["as_found_result"] == PASS for p in points)
	left_ok = all(p["as_left_result"] == PASS for p in points)
	if found_ok:
		return IN_TOLERANCE
	if left_ok:
		return ADJUSTED
	return FAILED


def as_found_failed(result: str) -> bool:
	"""True when the instrument was out of tolerance before adjustment, so what it measured since its
	last good calibration needs an impact assessment."""
	return result in (ADJUSTED, OUT_AS_FOUND, FAILED)


def next_due(calibrated_on, interval_days) -> date | None:
	days = int(interval_days or 0)
	start = _day(calibrated_on)
	if not start or days <= 0:
		return None
	return start + timedelta(days=days)


def instrument_status(instrument: dict, today, due_soon_days: int = DEFAULT_DUE_SOON_DAYS) -> str:
	"""Where an instrument stands: Out of Service, Out of Tolerance (its last calibration failed as
	left), Not Calibrated, Overdue, Due Soon or Calibrated.

	`instrument`: out_of_service, last_result, last_calibrated_on, next_due_on."""
	today = _day(today)
	if instrument.get("out_of_service"):
		return OUT_OF_SERVICE
	if instrument.get("last_result") == FAILED:
		return OUT_OF_TOLERANCE
	if not instrument.get("last_calibrated_on"):
		return NOT_CALIBRATED
	due = _day(instrument.get("next_due_on"))
	if due is None:
		return CALIBRATED
	if due < today:
		return OVERDUE
	if (due - today).days <= due_soon_days:
		return DUE_SOON
	return CALIBRATED


def findings(instruments: list[dict], today, due_soon_days: int = DEFAULT_DUE_SOON_DAYS) -> list[dict]:
	"""Agent Suggestion dicts: instruments overdue (Critical when critical), due soon, out of tolerance
	or never calibrated, and calibrations whose as-found result needs an impact assessment.

	Each instrument: name, title, critical, machine and the status fields; optionally
	`open_assessment`: the calibration record whose as-found failure has no impact assessment yet."""
	out = []
	for i in instruments:
		status = instrument_status(i, today, due_soon_days)
		label = f"{i['name']}" + (f" ({i['title']})" if i.get("title") else "")
		common = {
			"category": "Quality",
			"reference_doctype": "Measuring Instrument",
			"reference_name": i["name"],
		}
		evidence = {
			"status": status,
			"next_due_on": str(i.get("next_due_on") or ""),
			"machine": i.get("machine"),
			"critical": bool(i.get("critical")),
		}
		if status == OVERDUE:
			out.append(
				{
					**common,
					"rule_key": f"calibration:overdue:{i['name']}",
					"severity": "Critical" if i.get("critical") else "Warning",
					"title": f"Calibration of {label} is overdue",
					"suggestion": f"{label} was due for calibration on {i.get('next_due_on')}. Calibrate it, or "  # nosemgrep
					"take it out of service, before relying on its readings.",
					"evidence": evidence,
				}
			)
		elif status == DUE_SOON:
			out.append(
				{
					**common,
					"rule_key": f"calibration:due:{i['name']}",
					"severity": "Info",
					"title": f"Calibration of {label} is due by {i.get('next_due_on')}",
					"suggestion": f"Schedule the calibration of {label}, due on {i.get('next_due_on')}.",
					"evidence": evidence,
				}
			)
		elif status == OUT_OF_TOLERANCE:
			out.append(
				{
					**common,
					"rule_key": f"calibration:out-of-tolerance:{i['name']}",
					"severity": "Critical" if i.get("critical") else "Warning",
					"title": f"{label} is out of tolerance",
					"suggestion": f"The last calibration of {label} failed as left. Repair or replace it, and "  # nosemgrep
					"take it out of service until it passes.",
					"evidence": evidence,
				}
			)
		elif status == NOT_CALIBRATED and i.get("critical"):
			out.append(
				{
					**common,
					"rule_key": f"calibration:never:{i['name']}",
					"severity": "Warning",
					"title": f"Critical instrument {label} has no calibration",
					"suggestion": f"Calibrate {label} before its readings are used for quality decisions.",
					"evidence": evidence,
				}
			)
		if i.get("open_assessment"):
			out.append(
				{
					**common,
					"rule_key": f"calibration:impact:{i['open_assessment']}",
					"severity": "Warning",
					"title": f"{label} was found out of tolerance: assess the impact",
					"suggestion": f"Calibration {i['open_assessment']} found {label} out of tolerance before "  # nosemgrep
					"adjustment. Assess what it measured since its last good calibration and record the "
					"impact assessment on the calibration record.",
					"reference_doctype": "Calibration Record",
					"reference_name": i["open_assessment"],
					"evidence": evidence,
				}
			)
	return out


REGISTER_KINDS = ("Machine", "Facility Asset", "P&ID Equipment", "Measuring Instrument", "Topology Asset")


def register_row(kind: str, record: dict) -> dict:
	"""One row of the equipment register from a Machine, Facility Asset, PID Component, Measuring
	Instrument or Topology Asset, with the same columns for each."""
	if kind not in REGISTER_KINDS:
		raise ValueError(f"unknown register kind {kind!r}")
	return {
		"kind": kind,
		"identifier": record.get("identifier") or record.get("name"),
		"title": record.get("title") or record.get("description") or "",
		"location": record.get("location") or "",
		"manufacturer": record.get("manufacturer") or "",
		"model_number": record.get("model_number") or "",
		"serial_number": record.get("serial_number") or "",
		"firmware_version": record.get("firmware_version") or "",
		"installed_on": record.get("installed_on"),
		"status": record.get("status") or "",
		"calibration_status": record.get("calibration_status") or "",
		"next_due_on": record.get("next_due_on"),
		"doctype": record.get("doctype"),
		"name": record.get("name"),
		"missing": [
			label
			for field, label in (
				("manufacturer", "manufacturer"),
				("model_number", "model"),
				("serial_number", "serial number"),
			)
			if kind in ("Machine", "Facility Asset", "Measuring Instrument") and not record.get(field)
		],
	}
