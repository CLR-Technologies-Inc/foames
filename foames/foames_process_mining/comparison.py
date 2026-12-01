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

"""Descriptive before/after process comparison. Pure: no Frappe or site dependency.

The caller supplies observation windows, process boundary activities and an optional string-valued
case attribute identifying a comparable product or cohort. Completion throughput uses the window
duration, never the gap between the first and last observed events. Only cases with an observed
start and completion contribute cycle times. Missing starts, unfinished cases and changed cohort
mix suppress aggregate changes instead of manufacturing an improvement claim.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from statistics import mean, median

from foames.foames_process_mining import discovery
from foames.foames_process_mining.eventlog import COMPLETE, START, EventLog, parse_timestamp


def observation_window(since: str | datetime, until: str | datetime) -> tuple[datetime, datetime]:
	"""A positive half-open UTC window; naive timestamps follow EventLog's UTC convention."""
	try:
		start, end = _utc(since), _utc(until)
	except (TypeError, ValueError, OverflowError) as exc:
		raise ValueError("Observation windows need valid start and end timestamps") from exc
	if end <= start:
		raise ValueError("Observation window end must be after its start")
	return start, end


def compare_periods(
	baseline: EventLog,
	after: EventLog,
	*,
	baseline_window: tuple[str | datetime, str | datetime],
	after_window: tuple[str | datetime, str | datetime],
	start_activity: str,
	completion_activity: str,
	start_lifecycle: str = START,
	cohort_attribute: str | None = None,
) -> dict:
	"""Compare completion-window cohorts without attributing a cause to the observed changes.

	A case completes at its first complete event for ``completion_activity``. Its cycle starts at
	the first ``start_activity`` event with ``start_lifecycle``. Those boundaries can precede the
	window if the supplied log actually contains them. Future events never close a case early.
	Cases with multiple product values remain conflicting; missing products remain unknown.
	"""
	if not isinstance(start_activity, str) or not start_activity.strip():
		raise ValueError("A start activity is required")
	if not isinstance(completion_activity, str) or not completion_activity.strip():
		raise ValueError("A completion activity is required")
	if start_lifecycle not in (START, COMPLETE):
		raise ValueError("Start lifecycle must be start or complete")
	if cohort_attribute is not None and (
		not isinstance(cohort_attribute, str) or not cohort_attribute.strip()
	):
		raise ValueError("Cohort attribute must be a non-empty attribute name")
	before_window = observation_window(*baseline_window)
	next_window = observation_window(*after_window)
	if next_window[0] < before_window[1]:
		raise ValueError("The after window must start at or after the baseline window ends")
	options = (start_activity, completion_activity, start_lifecycle, cohort_attribute)
	before = _period(baseline, before_window, *options)
	later = _period(after, next_window, *options)
	before_strata = {(row["status"], row["value"]): row for row in before["strata"]}
	after_strata = {(row["status"], row["value"]): row for row in later["strata"]}
	keys = sorted(before_strata.keys() | after_strata.keys(), key=lambda key: (key[0], key[1] or ""))
	mix_equal = _same_mix(before, later)
	reasons = []
	if cohort_attribute is None:
		reasons.append("cohort_attribute_not_declared")
	elif any(row["status"] != "known" for row in [*before["strata"], *later["strata"]]):
		reasons.append("unknown_or_conflicting_cohort")
	if mix_equal is False:
		reasons.append("completed_cohort_mix_differs")
	elif mix_equal is None:
		reasons.append("completed_cohort_mix_not_observable")
	matched = []
	for key in keys:
		left, right = before_strata.get(key), after_strata.get(key)
		matched.append(
			{
				"status": key[0],
				"value": key[1],
				"baseline": left,
				"after": right,
				"changes": _changes(left, right, [] if key[0] == "known" else ["cohort_not_known"]),
			}
		)
	return {
		"definition": {
			"start_activity": start_activity,
			"start_lifecycle": start_lifecycle,
			"completion_activity": completion_activity,
			"completion_lifecycle": COMPLETE,
			"cohort_attribute": cohort_attribute,
			"cohort": "first completion timestamp in [since, until)",
			"period_population": "window completions and unfinished cases with window events or an observed start before cutoff; earlier completions excluded",
			"throughput_unit": "observed completed cases per observation hour",
		},
		"baseline": before,
		"after": later,
		"aggregate_changes": _changes(before, later, reasons),
		"cohort_mix_equal": mix_equal,
		"stratum_comparisons": matched,
		"causal_effect": None,
		"limits": [
			"This is a descriptive comparison, not a causal effect or a production-output estimate.",
			"Cycle times are conditional on observed process boundaries; no missing work is inferred.",
			"An observation hour is elapsed UTC time, not planned production time or machine run time.",
			"Missing events can reduce observed completion rates; rates do not estimate actual production output.",
			"A supplied product attribute does not control staffing, season, feed quality or other confounders.",
			"Observation gaps do not establish idle or running time; use the OEE ledger for availability.",
		],
	}


def _utc(value):
	if not isinstance(value, (str, datetime)):
		raise TypeError("Timestamp must be a string or datetime")
	parsed = parse_timestamp(value)
	return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def _cohort(events, attribute):
	if attribute is None:
		return "undeclared", None
	values = [e.attributes[attribute] for e in events if e.attributes.get(attribute) is not None]
	if not values:
		return "missing", None
	if any(not isinstance(value, str) or not value.strip() for value in values):
		return "invalid", None
	unique = set(values)
	return ("known", next(iter(unique))) if len(unique) == 1 else ("conflicting", None)


def _period(log, window, start_activity, completion_activity, start_lifecycle, cohort_attribute):
	since, until = window
	records, duplicates, repeated_completions, post_completion = [], 0, [], []
	for case_id, trace in log.traces().items():
		# A later export may contain future outcomes: do not use them at this cutoff.
		seen = [event for event in trace if _utc(event.timestamp) < until]
		if not seen:
			continue
		starts = [e for e in seen if e.activity == start_activity and e.lifecycle == start_lifecycle]
		ends = [e for e in seen if e.activity == completion_activity and e.lifecycle == COMPLETE]
		start = starts[0] if starts else None
		end = ends[0] if ends else None
		in_window = any(_utc(e.timestamp) >= since for e in seen)
		if end and _utc(end.timestamp) < since:
			continue
		if not in_window and start is None:
			continue
		complete = end is not None
		valid = complete and start is not None and _utc(start.timestamp) <= _utc(end.timestamp)
		# Attributes after completion cannot retroactively identify the completed cohort.
		context = [e for e in seen if end is None or _utc(e.timestamp) <= _utc(end.timestamp)]
		cohort = _cohort(context, cohort_attribute)
		cycle = (_utc(end.timestamp) - _utc(start.timestamp)).total_seconds() if valid else None
		cycle_events = [e for e in context if _utc(e.timestamp) >= _utc(start.timestamp)] if valid else []
		keys = [(e.activity, e.lifecycle, _utc(e.timestamp), e.resource) for e in context]
		case_duplicates = len(keys) - len(set(keys))
		duplicates += case_duplicates
		if len(ends) > 1:
			repeated_completions.append(case_id)
		if end and any(_utc(e.timestamp) > _utc(end.timestamp) for e in seen):
			post_completion.append(case_id)
		records.append(
			{
				"case_id": case_id,
				"complete": complete,
				"start_observed": start is not None,
				"invalid_order": bool(complete and start is not None and not valid),
				"cycle": cycle,
				"events": cycle_events,
				"cohort": cohort,
				"events_in_window": in_window,
				"ambiguous_events": bool(case_duplicates or len(ends) > 1),
				"start_before_window": bool(start and _utc(start.timestamp) < since),
			}
		)
	hours = (until - since).total_seconds() / 3600
	metrics = _metrics(records, hours)
	groups = defaultdict(list)
	for record in records:
		groups[record["cohort"]].append(record)
	strata = [
		{"status": key[0], "value": key[1], **_metrics(members, hours)}
		for key, members in sorted(groups.items(), key=lambda item: (item[0][0], item[0][1] or ""))
	]
	return {
		"window": {"since": since.isoformat(), "until": until.isoformat(), "hours": hours},
		**metrics,
		"strata": strata,
		"data_quality": {
			"exact_activity_timestamp_duplicates": duplicates,
			"repeated_completion_cases": sorted(repeated_completions),
			"events_after_first_completion_cases": sorted(post_completion),
			"duplicate_policy": "retained because an event identity is not available; inspect before interpretation",
		},
	}


def _metrics(records, hours):
	completed = [row for row in records if row["complete"]]
	cycles = [row for row in completed if row["cycle"] is not None]
	values = [row["cycle"] for row in cycles]
	open_cases = [row for row in records if not row["complete"] and row["start_observed"]]
	unclassified = [row for row in records if not row["complete"] and not row["start_observed"]]
	log = EventLog(e for row in cycles for e in row["events"])
	rework = discovery.rework(log)
	return {
		"observed_cases": len(records),
		"cases_with_events_in_window": sum(row["events_in_window"] for row in records),
		"completed_cases": len(completed),
		"completed_case_ids": sorted(row["case_id"] for row in completed),
		"completed_cases_per_hour": len(completed) / hours,
		"cycle_time_seconds": {
			"cases": len(values),
			"mean": mean(values) if values else None,
			"median": median(values) if values else None,
			"min": min(values) if values else None,
			"max": max(values) if values else None,
		},
		"completed_without_start_cases": sorted(
			row["case_id"] for row in completed if not row["start_observed"]
		),
		"invalid_boundary_order_cases": sorted(row["case_id"] for row in completed if row["invalid_order"]),
		"ambiguous_event_cases": sorted(row["case_id"] for row in records if row["ambiguous_events"]),
		"completed_with_start_before_window": sum(row["start_before_window"] for row in cycles),
		"open_at_end_cases": sorted(row["case_id"] for row in open_cases),
		"unclassified_at_end_cases": sorted(row["case_id"] for row in unclassified),
		"rework_cases": rework,
		"rework_case_rates": {activity: count / len(cycles) for activity, count in sorted(rework.items())},
		"bottlenecks": _waiting(log),
		"variants": [
			{"activities": list(variant), "cases": len(ids), "share": len(ids) / len(cycles)}
			for variant, ids in log.variants().items()
		],
	}


def _waiting(log):
	"""Only a recorded start after a preceding completion establishes a waiting observation."""
	waits = defaultdict(list)
	for events in log.traces().values():
		last_complete = None
		for event in events:
			if event.lifecycle == START and last_complete is not None:
				waits[event.activity].append((_utc(event.timestamp) - last_complete).total_seconds())
			elif event.lifecycle == COMPLETE:
				last_complete = _utc(event.timestamp)
	return sorted(
		[
			{
				"activity": activity,
				"observations": len(values),
				"total_waiting_seconds": sum(values),
				"mean_waiting_seconds": mean(values),
				"median_waiting_seconds": median(values),
			}
			for activity, values in waits.items()
		],
		key=lambda row: (-row["total_waiting_seconds"], row["activity"]),
	)


def _same_mix(before, after):
	left_total, right_total = before["completed_cases"], after["completed_cases"]
	if not left_total or not right_total:
		return None
	if any(row["status"] != "known" for row in [*before["strata"], *after["strata"]]):
		return None
	left = {(r["status"], r["value"]): r["completed_cases"] for r in before["strata"] if r["completed_cases"]}
	right = {(r["status"], r["value"]): r["completed_cases"] for r in after["strata"] if r["completed_cases"]}
	return left.keys() == right.keys() and all(
		left[key] * right_total == right[key] * left_total for key in left
	)


def _changes(before, after, reasons):
	blocks = list(reasons)
	if before is None or after is None:
		blocks.append("cohort_absent_in_one_period")
	if before and after and (not before["completed_cases"] or not after["completed_cases"]):
		blocks.append("no_completed_cases_in_one_period")
	if before and after and set(before["completed_case_ids"]) & set(after["completed_case_ids"]):
		blocks.append("completed_cases_overlap_between_periods")
	for label, period in (("baseline", before), ("after", after)):
		if period is not None and period["ambiguous_event_cases"]:
			blocks.append(f"{label}_ambiguous_or_repeated_events")
	cycle_blocks = list(blocks)
	for label, period in (("baseline", before), ("after", after)):
		if period is None:
			continue
		if period["completed_without_start_cases"] or period["invalid_boundary_order_cases"]:
			cycle_blocks.append(f"{label}_completion_boundaries_incomplete")
		if period["open_at_end_cases"] or period["unclassified_at_end_cases"]:
			cycle_blocks.append(f"{label}_unfinished_cases_at_cutoff")
	return {
		"completed_cases_per_hour": _change(before, after, "completed_cases_per_hour", blocks),
		"median_cycle_seconds": _change(before, after, "cycle_time_seconds", cycle_blocks),
	}


def _change(before, after, field, reasons):
	def value(period):
		if period is None:
			return None
		return period[field]["median"] if field == "cycle_time_seconds" else period[field]

	left, right = value(before), value(after)
	allowed = not reasons and left is not None and right is not None
	return {
		"baseline": left,
		"after": right,
		"difference": right - left if allowed else None,
		"relative_change": (right - left) / left if allowed and left != 0 else None,
		"withheld_reasons": list(reasons),
	}
