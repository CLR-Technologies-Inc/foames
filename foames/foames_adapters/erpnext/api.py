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

"""Whitelisted endpoints of the ERPNext adapter, for agents, operator screens and integrations.

All calls need a logged-in user. Reads need the FoaMES Operator, Engineer or Integration role (or
System Manager); queuing a posting needs create permission on ERPNext Outbox, and the posting is
then performed as that user, so ERPNext's own permissions on Stock Entry, Job Card and Work Order
apply.
"""

import json
from datetime import datetime

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from foames.foames_adapters.erpnext import ADAPTER_KEY, erpnext_installed
from foames.foames_adapters.erpnext import postings as rules

READ_ROLES = ("System Manager", "FoaMES Engineer", "FoaMES Operator", "FoaMES Integration", "FoaMES Quality")


def _require_erpnext():
	if not erpnext_installed():
		frappe.throw(_("ERPNext is not installed on this site"), frappe.ValidationError)


def _require_read():
	_require_erpnext()
	if not set(frappe.get_roles()) & set(READ_ROLES):
		frappe.throw(_("Not permitted"), frappe.PermissionError)


@frappe.whitelist()
def get_operations() -> list[dict]:
	"""The outbox operations and what each payload needs."""
	return [
		{
			"operation": op.label,
			"required": list(op.required),
			"optional": list(op.optional),
			"doctype": op.doctype,
			"reference_type": op.reference_type,
		}
		for op in rules.OPERATIONS.values()
	]


@frappe.whitelist()
def get_work_order(name: str) -> dict:
	"""A Work Order with its operations and required items, resolved through the adapter."""
	_require_read()
	from foames.foames_adapters import get_adapter

	resolved = get_adapter(ADAPTER_KEY).resolve("Work Order", name)
	if not resolved:
		frappe.throw(_("Work Order {0} does not exist").format(name), frappe.DoesNotExistError)
	return resolved.data


@frappe.whitelist()
def list_open_work_orders(workstation: str | None = None, limit: int = 100) -> list[dict]:
	_require_read()
	from foames.foames_adapters.erpnext.details import open_work_orders

	return open_work_orders(workstation, limit=int(limit))


@frappe.whitelist()
def list_open_job_cards(
	workstation: str | None = None, machine: str | None = None, limit: int = 200
) -> list[dict]:
	"""Open Job Cards, optionally for one workstation or for the workstation a Machine points at."""
	_require_read()
	from foames.foames_adapters.erpnext.details import open_job_cards
	from foames.foames_adapters.erpnext.floor import machine_workstations

	if machine:
		workstation = machine_workstations([machine]).get(machine)
		if not workstation:
			return []
	return open_job_cards(workstation, limit=int(limit))


@frappe.whitelist(methods=["POST"])
def post(
	operation: str,
	payload: str | dict,
	idempotency_key: str,
	sequence_group: str | None = None,
	reference_doctype: str | None = None,
	reference_name: str | None = None,
) -> dict:
	"""Queue a posting to ERPNext. Returns the outbox record and whether it was already queued."""
	_require_erpnext()
	frappe.has_permission("ERPNext Outbox", "create", throw=True)
	if isinstance(payload, str):
		try:
			payload = json.loads(payload)
		except ValueError:
			frappe.throw(_("payload must be a JSON object"))
	if operation not in rules.OPERATIONS:
		frappe.throw(_("{0} is not an ERPNext outbox operation").format(frappe.bold(operation)))
	try:
		rules.prepare(rules.OPERATIONS[operation], payload)  # skipcq: TYP-050
	except ValueError as e:
		frappe.throw(str(e))
	from foames.foames_adapters.doctype.erpnext_outbox.erpnext_outbox import enqueue_posting

	name, created = enqueue_posting(  # skipcq: TYP-050
		operation, payload, idempotency_key, sequence_group, reference_doctype, reference_name
	)
	return {"outbox": name, "already_queued": not created, **get_posting(name)}


@frappe.whitelist()
def get_posting(name: str) -> dict:
	"""Status of a queued posting."""
	_require_read()
	values = frappe.db.get_value(
		"ERPNext Outbox",
		name,
		[
			"name",
			"operation",
			"status",
			"attempts",
			"next_attempt_at",
			"erp_doctype",
			"erp_document",
			"last_error",
			"response",
		],
		as_dict=True,
	)
	if not values:
		frappe.throw(_("Posting {0} does not exist").format(name), frappe.DoesNotExistError)
	# What ERPNext recorded (for a Manufacture entry, the finished good's batch and serial numbers
	# under `finished_good`), decoded so a poller reads it as data.
	try:
		values["response"] = json.loads(values["response"]) if values.get("response") else None
	except ValueError:
		pass
	return values


@frappe.whitelist(methods=["POST"])
def post_inspection_from_measurements(
	reference_type: str,
	reference_name: str,
	machine: str,
	since: str | datetime,
	until: str | datetime | None = None,
	specifications: str | list | None = None,
	submit: bool = True,
	remarks: str | None = None,
) -> dict:
	"""Queue a Quality Inspection for a Job Card or Stock Entry from a machine's Measurement
	events between `since` and `until`: one reading per measurement name (or per name listed in
	`specifications`, a list or JSON list), with the last ten values each, judged by ERPNext against
	the template's limits. Returns the outbox record, or says that there were no measurements."""
	from foames.foames_adapters.erpnext.quality import measurement_readings, queue_inspection

	_require_erpnext()
	frappe.has_permission("ERPNext Outbox", "create", throw=True)
	frappe.has_permission("Machine Event", "read", throw=True)
	if isinstance(specifications, str):
		try:
			specifications = json.loads(specifications)
		except ValueError:
			specifications = [s.strip() for s in specifications.split(",") if s.strip()]
	until = until or now_datetime()
	readings = measurement_readings(machine, since, until, specifications)  # skipcq: TYP-050
	if not readings:
		return {"name": None, "readings": [], "message": _("No measurements in that window")}
	try:
		rules.prepare(
			rules.OPERATIONS["Quality Inspection"],
			{"reference_type": reference_type, "reference_name": reference_name, "readings": readings},
		)
	except ValueError as e:
		frappe.throw(str(e))
	extra = {"submit": bool(submit)}
	if remarks:
		extra["remarks"] = remarks  # skipcq: TYP-060
	window = (machine, str(get_datetime(since)), str(get_datetime(until)))
	name, created = queue_inspection(
		reference_type, reference_name, readings, source=window, **extra
	)  # skipcq: TYP-050
	return {"name": name, "created": created, "readings": readings}


@frappe.whitelist(methods=["POST"])
def process_outbox_now() -> int:
	"""Perform due postings now instead of waiting for the scheduler. For tests and operators."""
	frappe.only_for(("System Manager", "FoaMES Engineer"))
	from foames.foames_adapters.doctype.erpnext_outbox.erpnext_outbox import process_outbox

	return process_outbox()
