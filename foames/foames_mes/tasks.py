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
from frappe.utils import add_to_date, now_datetime


def mark_stale_machines_unknown():
	"""A machine that has not reported for the configured time is Unknown, not quietly Running.

	The transition is written as a Machine Event (source System) at the moment the signal counted as
	lost, so the OEE ledger, which is built from state events, stops crediting run time there.
	"""
	minutes = frappe.db.get_single_value("Machine Data Settings", "stale_after_minutes") or 15
	cutoff = add_to_date(now_datetime(), minutes=-minutes)
	# Plain SQL through the query builder: a machine with no Last Seen at all does not match "<"
	# (there is nothing to time out), and the value comes back exactly as stored. On Frappe v15,
	# get_all returned this Datetime column empty for a row its own filter had matched, which
	# would have stamped the event "now" instead of at last_seen + minutes.
	machine = frappe.qb.DocType("Machine")
	stale = (
		frappe.qb.from_(machine)
		.select(machine.name, machine.last_seen)
		.where(
			machine.status.notin(["Unknown", "Down"]) & (machine.last_seen < cutoff) & (machine.disabled == 0)
		)
		.run(as_dict=True)
	)
	for m in stale:
		frappe.get_doc(
			{
				"doctype": "Machine Event",
				"machine": m.name,
				"event_type": "State",
				"state": "Unknown",
				"source": "System",
				"timestamp": add_to_date(m.last_seen, minutes=minutes),
				"text": f"no event for {minutes} minutes",
			}
		).insert(ignore_permissions=True)
	return [m.name for m in stale]


def run_suggestion_rules():
	"""Scheduled hourly: raise suggestions from the built-in and registered rules."""
	from foames.foames_mes.doctype.agent_suggestion.agent_suggestion import raise_suggestions
	from foames.foames_mes.floor import collect_findings, floor_snapshot

	return raise_suggestions(collect_findings(floor_snapshot(days=1)))


def compute_daily_oee():
	from foames.foames_mes.doctype.oee_period.oee_period import compute_daily_oee as compute

	return compute()


def check_maintenance_plans():
	"""Scheduled hourly: read the maintenance meters and raise suggestions for plans coming due."""
	from foames.foames_mes.doctype.maintenance_plan.maintenance_plan import check_maintenance_plans as check

	return check()


def check_material_flow():
	"""Scheduled every 10 minutes: lineside stock, the line-dry forecast and material queues."""
	from foames.foames_mes.material_flow import check_material_flow as check

	return check()


def recognize_milestones():
	"""Scheduled daily: recognize people for the milestones they reached."""
	from foames.foames_mes.doctype.recognition.recognition import recognize_milestones as recognize

	return recognize()


def recognize_team_highlights():
	"""Scheduled weekly: highlights per line for the last complete week."""
	from foames.foames_mes.doctype.recognition.recognition import recognize_team_highlights as recognize

	return recognize()


def check_pfmeas():
	"""Scheduled daily: compare each Released PFMEA with what the floor recorded and raise suggestions."""
	from foames.foames_mes.doctype.pfmea.pfmea import check_pfmeas as check

	return check()


def check_calibrations(today=None) -> list[str]:
	"""Scheduled daily: keep each instrument's calibration status current and raise suggestions for
	calibrations overdue or due soon, instruments out of tolerance or never calibrated, and as-found
	failures still waiting for an impact assessment."""
	from frappe.utils import getdate, nowdate

	from foames.foames_mes import calibration as cal
	from foames.foames_mes.doctype.agent_suggestion.agent_suggestion import raise_suggestions
	from foames.foames_mes.doctype.measuring_instrument.measuring_instrument import refresh_statuses

	if not frappe.db.table_exists("Measuring Instrument"):
		return []
	today = getdate(today or nowdate())
	refresh_statuses(today)
	open_assessments = {}
	for record in frappe.get_all(
		"Calibration Record",
		filters={"docstatus": 1, "result": ("in", (cal.ADJUSTED, cal.OUT_AS_FOUND, cal.FAILED))},
		fields=["name", "instrument", "impact_assessment"],
		order_by="calibrated_on asc",
	):
		if not (record.impact_assessment or "").strip():
			open_assessments[record.instrument] = record.name
	instruments = [
		{**doc, "open_assessment": open_assessments.get(doc.name)}
		for doc in frappe.get_all(
			"Measuring Instrument",
			fields=[
				"name",
				"title",
				"critical",
				"machine",
				"out_of_service",
				"last_result",
				"last_calibrated_on",
				"next_due_on",
			],
		)
	]
	return raise_suggestions(cal.findings(instruments, today), agent="foames-calibration")
