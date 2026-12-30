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

"""Crop plans and crop seasons: the dated task schedule, task status from work-instruction runs, and
the findings for people to act on.

Pure: imports nothing from Frappe. A plan's tasks are placed by day of the season, where day 1 is
the season's start date, so a task from day 10 to day 12 runs on the 10th, 11th and 12th days.
"""

from datetime import date, timedelta

# Season statuses.
PLANNED, ACTIVE, COMPLETED, CANCELLED = "Planned", "Active", "Completed", "Cancelled"
OPEN_SEASONS = (PLANNED, ACTIVE)

# Task statuses, and how a Work Instruction Run's status maps onto them.
PENDING, IN_PROGRESS, DONE, STOPPED = "Pending", "In Progress", "Done", "Stopped"
RUN_TO_TASK = {"In Progress": IN_PROGRESS, "On Hold": IN_PROGRESS, "Completed": DONE, "Aborted": STOPPED}


def day_date(start, day):
	"""The calendar date of a season day (day 1 is the start date)."""
	return start + timedelta(days=int(day) - 1)


def season_end(start, period_days):
	"""The last day of a season that lasts ``period_days`` days."""
	if int(period_days) < 1:
		raise ValueError("A season lasts at least one day")
	return day_date(start, period_days)


def plan_errors(tasks, period_days):
	"""Problems with a plan's tasks, as messages. Empty when the plan is sound."""
	errors = []
	period = int(period_days or 0)
	if period < 1:
		errors.append("The season length must be at least one day")
	for i, task in enumerate(tasks, start=1):
		name = (task.get("task_name") or "").strip() or f"row {i}"
		first, last = int(task.get("start_day") or 0), int(task.get("end_day") or 0)
		if first < 1:
			errors.append(f"{name}: the start day must be 1 or later")
		if last < first:
			errors.append(f"{name}: the end day must be on or after the start day")
		if last > period >= 1:
			errors.append(f"{name}: the end day {last} falls after the season's {period} days")
	return errors


def schedule(start, tasks):
	"""Dated rows for a season, in plan order: task name, work instruction, planned start and end."""
	rows = []
	for task in tasks:
		rows.append(
			{
				"task_name": (task.get("task_name") or "").strip(),
				"work_instruction": task.get("work_instruction") or None,
				"planned_start": day_date(start, task.get("start_day") or 1),
				"planned_end": day_date(start, task.get("end_day") or task.get("start_day") or 1),
			}
		)
	return rows


def task_status(run_status):
	"""A season task's status from its run's status; no run means Pending."""
	if not run_status:
		return PENDING
	return RUN_TO_TASK.get(run_status, IN_PROGRESS)


def season_status(current, task_statuses):
	"""A Planned season becomes Active once any task has started; other statuses are set by people."""
	if current == PLANNED and any(s != PENDING for s in task_statuses):
		return ACTIVE
	return current


def _as_date(value):
	if isinstance(value, date):
		return value
	return date.fromisoformat(str(value)[:10])


def findings(seasons, today):
	"""Agent Suggestion findings for open seasons.

	``seasons`` is an iterable of dicts with ``name``, ``title``, ``status``, ``end_date`` and
	``tasks`` (each with ``name`` when stored, ``idx``, ``task_name``, ``planned_start``, ``planned_end``, ``status``).
	A task past its planned end that is not Done raises a Warning (a Stopped task, whose run was
	aborted, still needs its work); an Active season past its end date with every task Done raises
	an Info to close it; a Planned season whose first dated task is due raises an Info to start."""
	today = _as_date(today)
	out = []
	for season in seasons:
		if season.get("status") not in OPEN_SEASONS:
			continue
		out.extend(overdue_tasks(season, today))
		out.extend(_ready_to_close(season, today))
		out.extend(_due_to_start(season, today))
	return out


def _label(season):
	return season["name"], season.get("title") or season["name"]


def overdue_tasks(record, today, doctype="Crop Season", rule="crop-season-overdue"):
	"""A Warning for each task of ``record`` past its planned end that is not Done. Crop Seasons and
	Livestock Groups share the task table, so both use this rule with their own DocType and key."""
	today = _as_date(today)
	name, title = _label(record)
	for task in record.get("tasks") or []:
		if task.get("status") == DONE or not task.get("planned_end"):
			continue
		end = _as_date(task["planned_end"])
		if end >= today:
			continue
		yield {
			# The task row's own name stays with the task when rows above it are removed.
			"rule_key": f"{rule}:{name}:{task.get('name') or task['idx']}",
			"title": f"{title}: {task['task_name']} is overdue",
			"category": "Schedule",
			"severity": "Warning",
			"suggestion": (
				f"{task['task_name']} was planned to finish on {end.isoformat()} and is "
				f"{task.get('status') or PENDING}. Start, restart or finish its work "
				"instruction, or record why it moved."
			),
			"reference_doctype": doctype,
			"reference_name": name,
			"evidence": {
				"task": task["task_name"],
				"planned_end": end.isoformat(),
				"today": today.isoformat(),
			},
		}


def _ready_to_close(season, today):
	name, title = _label(season)
	end_date = season.get("end_date")
	tasks = season.get("tasks") or []
	if season["status"] != ACTIVE or not end_date or _as_date(end_date) >= today:
		return
	if not all(t.get("status") == DONE for t in tasks):
		return
	yield {
		"rule_key": f"crop-season-close:{name}",
		"title": f"{title} has finished its season",
		"category": "Schedule",
		"severity": "Info",
		"suggestion": "Every task is finished and the season has ended. Review the harvest records and mark the season Completed.",
		"reference_doctype": "Crop Season",
		"reference_name": name,
		"evidence": {"end_date": _as_date(end_date).isoformat(), "today": today.isoformat()},
	}


def _due_to_start(season, today):
	name, title = _label(season)
	starts = [_as_date(t["planned_start"]) for t in season.get("tasks") or [] if t.get("planned_start")]
	if season["status"] != PLANNED or not starts or min(starts) > today:
		return
	first = min(starts)
	yield {
		"rule_key": f"crop-season-start:{name}",
		"title": f"{title} is due to start",
		"category": "Schedule",
		"severity": "Info",
		"suggestion": f"The first task was planned for {first.isoformat()}. Start it from the season to make the season Active.",
		"reference_doctype": "Crop Season",
		"reference_name": name,
		"evidence": {"first_task": first.isoformat(), "today": today.isoformat()},
	}
