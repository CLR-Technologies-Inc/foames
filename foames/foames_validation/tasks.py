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

import frappe


def check_requalification(today=None) -> list[str]:
	"""Scheduled daily: raise an Agent Suggestion for each qualification that is Due Soon or Expired.
	Returns the suggestions created or reopened."""
	from foames.foames_mes.doctype.agent_suggestion.agent_suggestion import raise_suggestions
	from foames.foames_validation.api import qualification_rows
	from foames.foames_validation.qualification import findings

	if not frappe.db.table_exists("Validation Execution"):
		return []
	return raise_suggestions(findings(qualification_rows(today=today)), agent="foames-validation")


def check_deviations(today=None) -> list[str]:
	"""Scheduled daily: keep concession statuses and the deviations' Overdue flag current, and raise
	suggestions for overdue and recurring deviations, concessions that end soon, are used up or
	expired while in use, overdue CAPAs and effectiveness checks that are due."""
	from frappe.utils import getdate, nowdate

	from foames.foames_mes.doctype.agent_suggestion.agent_suggestion import raise_suggestions
	from foames.foames_validation import deviations as dv
	from foames.foames_validation.deviation_api import capa_rows, concession_rows, deviation_rows
	from foames.foames_validation.doctype.concession.concession import refresh_statuses

	if not frappe.db.table_exists("Deviation"):
		return []
	today = getdate(today or nowdate())
	refresh_statuses()
	deviations = deviation_rows()
	for d in deviations:
		overdue = 1 if dv.is_overdue(d, today) else 0
		if overdue != (d.get("overdue") or 0):
			frappe.db.set_value("Deviation", d["name"], "overdue", overdue, update_modified=False)
	found = dv.findings(deviations, concession_rows(), capa_rows(), today)
	return raise_suggestions(found, agent="foames-validation")


def check_system_oq(today=None) -> list[str]:
	"""Scheduled daily: interface flows that failed or are due, test accounts left enabled, and an
	overdue access review."""
	from foames.foames_validation.system_oq_api import check_system_oq as check

	return check(today)


def check_monitoring_periods(today=None) -> list[str]:
	"""Scheduled daily: re-evaluate open monitoring periods and raise suggestions for those that
	failed, ended short of their sample target, or reached it and wait for review."""
	from frappe.utils import getdate, nowdate

	from foames.foames_mes.doctype.agent_suggestion.agent_suggestion import raise_suggestions
	from foames.foames_validation.doctype.monitoring_period.monitoring_period import refresh_open_periods
	from foames.foames_validation.monitoring import findings

	if not frappe.db.table_exists("Monitoring Period"):
		return []
	return raise_suggestions(
		findings(refresh_open_periods(), getdate(today or nowdate())), agent="foames-validation"
	)
