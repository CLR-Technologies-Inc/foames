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

"""Where each machine and process stands on its qualifications, for the report, the scheduler,
the MCP server and external agents."""

from __future__ import annotations

import frappe
from frappe.utils import cint, getdate, nowdate

from foames.foames_kernel import record_scope
from foames.foames_kernel.access import readable
from foames.foames_validation import qualification as q

SUBJECT_COLUMNS = [
	"subject_type",
	"machine",
	"facility_asset",
	"topology_asset",
	"system_name",
	"process_name",
]


def subject_of(row) -> tuple[str, str | None]:
	"""("Machine", machine), ("Facility Asset", asset), ("Topology Asset", asset) or ("Other System",
	name) for an equipment qualification, ("Process", process) for PPQ and CPV."""
	return q.subject_of(dict(row))


def _list(for_user: bool):
	if not for_user:
		return frappe.get_all

	def list_for_user(doctype, **kwargs):
		kwargs.setdefault("limit_page_length", 0)
		return frappe.get_list(doctype, **kwargs)

	return list_for_user


def _approved_executions(filters: dict | None = None, for_user: bool = False) -> list[dict]:
	return _list(for_user)(
		"Validation Execution",
		filters={"docstatus": 1, **(filters or {})},
		fields=[
			"name",
			"protocol",
			"protocol_type",
			*SUBJECT_COLUMNS,
			"outcome",
			"reviewed_on",
			"qualified_until",
		],
		order_by="reviewed_on asc, creation asc",
	)


def _required_runs(protocol: str) -> int:
	return max(cint(frappe.db.get_value("Validation Protocol", protocol, "required_runs")), 1)


def _status(executions: list[dict], today, due_soon_days: int) -> dict:
	required = _required_runs(executions[-1]["protocol"]) if executions else 1
	return q.qualification_status(
		[
			{
				"name": e["name"],
				"protocol": e["protocol"],
				"outcome": e["outcome"],
				"approved_on": e["reviewed_on"],
				"qualified_until": getdate(e["qualified_until"]) if e["qualified_until"] else None,
			}
			for e in executions
		],
		today,
		required_runs=required,
		due_soon_days=due_soon_days,
	)


def subject_status(
	subject_type: str, subject: str, protocol_type: str, today=None, due_soon_days=q.DEFAULT_DUE_SOON_DAYS
) -> dict:
	"""The qualification status of one subject (a machine, facility asset, topology asset, other
	system or process) for one protocol type."""
	if subject_type == "Process":
		filters = {"process_name": subject}
	else:
		field = q.SUBJECT_FIELDS[subject_type]
		# records from before subject types existed have none set; subject_of reads them as machines
		filters = {field: subject}
	executions = [
		e
		for e in _approved_executions({"protocol_type": protocol_type, **filters})
		if subject_of(e) == (subject_type, subject)
	]
	return _status(executions, getdate(today or nowdate()), due_soon_days)


def qualification_rows(
	today=None,
	machine: str | None = None,
	process: str | None = None,
	protocol_type: str | None = None,
	due_soon_days: int = q.DEFAULT_DUE_SOON_DAYS,
	for_user: bool = False,
) -> list[dict]:
	"""One row per subject and protocol type that has an approved protocol, with its status.

	With `for_user=True` the rows rest only on protocols and executions the session user may read,
	and a machine they may not read has no row at all."""
	today = getdate(today or nowdate())
	protocol_filters = {"docstatus": 1}
	if protocol_type:
		protocol_filters["protocol_type"] = protocol_type  # skipcq: TYP-060
	subjects: dict[tuple, dict] = {}
	for p in _list(for_user)(
		"Validation Protocol",
		filters=protocol_filters,
		fields=["name", "protocol_type", *SUBJECT_COLUMNS, "approved_on"],
		order_by="approved_on asc, creation asc",
	):
		subject_type, subject = subject_of(p)
		if subject:
			subjects[(subject_type, subject, p.protocol_type)] = {"protocol": p.name, "executions": []}
	execution_filters = {"protocol_type": protocol_type} if protocol_type else {}
	executions = _approved_executions(execution_filters, for_user=for_user)
	if for_user:
		# An execution the reader may read can rest on a protocol they may not.
		readable_protocols = set(readable("Validation Protocol", sorted({e.protocol for e in executions})))
		executions = [e for e in executions if e.protocol in readable_protocols]
	for e in executions:
		subject_type, subject = subject_of(e)
		if not subject:
			continue
		entry = subjects.setdefault(
			(subject_type, subject, e.protocol_type), {"protocol": e.protocol, "executions": []}
		)
		entry["executions"].append(e)
	allowed = set(frappe.get_list("Machine", pluck="name", limit_page_length=0)) if for_user else None
	rows = []
	for (subject_type, subject, code), entry in sorted(subjects.items()):
		if not record_scope.in_scope({"subject_type": subject_type, "subject": subject}, allowed):
			continue
		if machine and not (subject_type == "Machine" and subject == machine):
			continue
		if process and not (subject_type == "Process" and subject == process):
			continue
		status = _status(entry["executions"], today, due_soon_days)
		rows.append(
			{
				"subject_type": subject_type,
				"subject": subject,
				"protocol_type": code,
				"protocol_name": q.protocol_type(code)["name"],
				"protocol": entry["executions"][-1]["protocol"] if entry["executions"] else entry["protocol"],
				**status,
			}
		)
	return rows


@frappe.whitelist()
def get_qualification_status(
	machine: str | None = None, process: str | None = None, protocol_type: str | None = None
) -> list[dict]:
	"""Qualification status per machine or process and protocol type: Qualified, Due Soon, Expired,
	Runs Pending or Not Qualified, with the date it lapses and the execution it rests on."""
	frappe.has_permission("Validation Execution", "read", throw=True)
	rows = qualification_rows(machine=machine, process=process, protocol_type=protocol_type, for_user=True)
	for row in rows:
		row["qualified_until"] = str(row["qualified_until"]) if row["qualified_until"] else None
	return rows
