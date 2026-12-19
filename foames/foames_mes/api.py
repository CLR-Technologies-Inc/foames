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

"""Machine-event ingest for PLC gateways, IoT bridges and the FoaMES gateways.

POST JSON to /api/method/foames.foames_mes.api.ingest_machine_events with the body
{"events": [...]} (or a single event object), signed as described in foames.foames_mes.signing.
Each event is {"machine": "<source id>", "type": "State|Count|Measurement|Alarm|Message",
"timestamp": ..., ...}. Unsigned calls need a logged-in user with the FoaMES Operator role.
A signature-authorised call may set "source" on each event to one of MQTT, OPC UA or WAFT,
so gateways posting through the webhook keep their attribution; anything else records "Webhook".
"""

import json

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, now_datetime
from frappe.utils.password import get_decrypted_password

from foames.foames_kernel.access import readable, require_read
from foames.foames_mes.doctype.machine.machine import get_machine_by_source
from foames.foames_mes.gateway.mapping import EventError, normalise_event
from foames.foames_mes.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, signature_digest, verify

# The gateway sources a signed webhook caller may claim; the Machine Event select holds the same values.
INGEST_SOURCES = ("MQTT", "OPC UA", "WAFT")


@frappe.whitelist(allow_guest=True, methods=["POST"])  # nosemgrep
def ingest_machine_events():
	body = frappe.request.get_data() if frappe.request else b""
	if not _authorised(body):
		frappe.throw(_("Invalid or missing signature"), frappe.AuthenticationError)
	try:
		data = json.loads(body or b"{}")
	except ValueError:
		frappe.throw(_("Body must be JSON"))
	if isinstance(data, list):
		events = data
	elif isinstance(data, dict) and "events" in data:
		events = data.get("events")
	else:
		events = [data]
	if not isinstance(events, list):
		frappe.throw(_("events must be a list"))
	guest = frappe.session.user == "Guest"
	if not guest:
		_require_event_target_access(events)
	source = "Webhook" if guest else "Manual"
	return record_events(events, source=source)


def _event_source(raw, default: str) -> str:
	"""The source one event records under. Only a signed webhook caller (default "Webhook") may
	claim a gateway source; logged-in callers and unknown values keep the default."""
	claimed = raw.get("source") if isinstance(raw, dict) else None
	return claimed if default == "Webhook" and claimed in INGEST_SOURCES else default


def _authorised(body: bytes) -> bool:
	roles = set(frappe.get_roles())
	if frappe.session.user != "Guest":
		return bool(roles & {"FoaMES Operator", "FoaMES Engineer", "System Manager"})
	secret = get_decrypted_password(
		"Machine Data Settings", "Machine Data Settings", "webhook_secret", raise_exception=False
	)
	if not secret:
		return False
	headers = frappe.request.headers
	tolerance = frappe.db.get_single_value("Machine Data Settings", "signature_tolerance_seconds") or 300
	signature = headers.get(SIGNATURE_HEADER)
	return verify(secret, headers.get(TIMESTAMP_HEADER), body, signature, tolerance) and _claim_signed_request(
		signature, tolerance
	)


def _claim_signed_request(signature: str, tolerance_seconds: int) -> bool:
	"""Atomically retain one valid signature until every timestamp it could authenticate expires."""
	now = now_datetime()
	frappe.db.delete("FoaMES Webhook Request", {"expires_at": ("<", now)})
	# A timestamp up to one tolerance interval in the future is valid for another full interval.
	# The extra second covers verify()'s inclusive boundary.
	expires_at = add_to_date(now, seconds=2 * max(int(tolerance_seconds), 1) + 1)
	try:
		frappe.get_doc(
			{
				"doctype": "FoaMES Webhook Request",
				"request_digest": signature_digest(signature),
				"expires_at": expires_at,
			}
		).insert(ignore_permissions=True)
	except (frappe.DuplicateEntryError, frappe.UniqueValidationError):
		return False
	return True


def _require_event_target_access(events: list) -> None:
	"""Check every valid target before a logged-in batch can create its first event.

	The ingestion role grants use of this API; read permission on the resolved Machine keeps that
	grant inside the caller's Machine User Permissions. Invalid and unknown events retain the normal
	per-event rejection behaviour because neither can reach a Machine Event insert.
	"""
	tz = site_timezone()
	for raw in events:
		try:
			event = normalise_event(raw, "Manual", tz=tz)
		except EventError:
			continue
		machine = get_machine_by_source(event["source_id"])
		if machine:
			require_read("Machine", machine)


def record_events(events: list[dict], source: str = "Manual") -> dict:
	"""Store a batch of raw events. Returns what was accepted and why the rest was not."""
	accepted, rejected = [], []
	for raw in events or []:
		try:
			name = record_event(raw, _event_source(raw, source))
			accepted.append(name)
		except EventError as e:
			rejected.append({"event": raw, "reason": str(e)})
		except (frappe.DuplicateEntryError, frappe.UniqueValidationError):
			# The event key is a unique column, so Frappe raises UniqueValidationError for a repeat.
			rejected.append({"event": raw, "reason": "duplicate event id"})
	return {"accepted": accepted, "rejected": rejected}


def record_event(raw: dict, source: str = "Manual") -> str:
	event = normalise_event(raw, source, tz=site_timezone())
	machine = get_machine_by_source(event.pop("source_id"))
	if not machine:
		raise EventError(f"no enabled machine has source id {raw.get('machine') or raw.get('source_id')!r}")
	payload = event.pop("payload")
	doc = frappe.get_doc(
		{"doctype": "Machine Event", "machine": machine, "payload": json.dumps(payload, default=str), **event}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def site_timezone():
	"""The zone Frappe stores naive datetimes in, so gateway timestamps compare with now_datetime()."""
	from zoneinfo import ZoneInfo

	from frappe.utils import get_system_timezone

	try:
		return ZoneInfo(get_system_timezone())
	except Exception:
		return None


# Current job -------------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def set_current_job(machine: str, reference: str | None = None, at=None) -> dict:
	"""Start a job on a machine, or end its current job by passing no reference.

	`reference` is an External Reference of type Job Card (any ERP). From `at` (default now) the
	machine's counts and run time belong to that job; the ERP adapter rolls up the job that ended.
	Needs write permission on the Machine (roles FoaMES Operator and Engineer have it).
	"""
	doc = frappe.get_doc("Machine", machine)
	doc.check_permission("write")
	doc.set_current_job(reference or None, at)
	return {
		"machine": doc.name,
		"current_job_reference": doc.current_job_reference,
		"current_job_since": doc.current_job_since,
	}


# Floor and suggestions --------------------------------------------------------------------------


@frappe.whitelist()
def get_floor_snapshot(days: int = 1, offset: int = 0, limit: int = 0) -> dict:
	"""The floor as one dict: machines with their counts and latest OEE, downtime by machine,
	missing ERP references and open suggestions. For the visual floor page and for external agents.
	Holds only the machines and records the caller may read. Always paged: `offset`/`limit` choose
	the machines (in name order); a limit of 0 or none returns the default page of 200, and a page
	holds at most 1000. `total_machines` reports the whole in-scope floor and `next_offset` the
	offset of the next page, or None after the last one."""
	from foames.foames_mes.floor import DEFAULT_PAGE_MACHINES, MAX_PAGE_MACHINES, floor_snapshot

	frappe.has_permission("Machine", "read", throw=True)
	limit = cint(limit)
	page = min(limit, MAX_PAGE_MACHINES) if limit > 0 else DEFAULT_PAGE_MACHINES
	return floor_snapshot(int(days), for_user=True, offset=offset, limit=page)


@frappe.whitelist()
def run_suggestion_rules(days: int = 1) -> list[str]:
	"""Run the built-in and registered rules now and return the suggestions created."""
	from foames.foames_mes.doctype.agent_suggestion.agent_suggestion import raise_suggestions
	from foames.foames_mes.floor import collect_findings, floor_snapshot

	frappe.has_permission("Agent Suggestion", "create", throw=True)
	# The rules see the whole floor, as the scheduler's do; the caller is told only about the
	# suggestions they may read.
	return readable("Agent Suggestion", raise_suggestions(collect_findings(floor_snapshot(int(days)))))


@frappe.whitelist()
def post_suggestion(
	title: str,
	category: str,
	suggestion: str,
	agent: str,
	severity: str = "Warning",
	reference_doctype: str | None = None,
	reference_name: str | None = None,
	evidence=None,
	rule_key: str | None = None,
) -> str:
	"""An external agent (for example through MCP) posts one suggestion for people to act on."""
	from foames.foames_mes.doctype.agent_suggestion.agent_suggestion import raise_suggestions

	frappe.has_permission("Agent Suggestion", "create", throw=True)
	if isinstance(evidence, str):
		evidence = json.loads(evidence)
	finding = {
		"title": title,
		"category": category,
		"suggestion": suggestion,
		"severity": severity,
		"reference_doctype": reference_doctype,
		"reference_name": reference_name,
		"evidence": evidence or {},
		"rule_key": rule_key or f"{agent}:{frappe.generate_hash(length=12)}",
	}
	created = raise_suggestions([finding], agent=agent)
	return (
		created[0]
		if created
		else frappe.db.get_value("Agent Suggestion", {"rule_key": finding["rule_key"]}, "name")
	)


# Material flow ---------------------------------------------------------------------------------------


@frappe.whitelist()
def get_material_status(machine: str | None = None) -> dict:
	"""Lineside bins and material queues as last checked, for the whole floor or one machine: stock on
	hand, use per hour, hours to dry, what to call for, queue counts and MPC levels."""
	from foames.foames_mes.material_flow import BIN_FIELDS, QUEUE_FIELDS, machine_summary

	frappe.has_permission("Lineside Bin", "read", throw=True)
	frappe.has_permission("Material Queue", "read", throw=True)
	filters = {"disabled": 0}
	if machine:
		require_read("Machine", machine)
		filters["machine"] = machine  # skipcq: TYP-060
	bins = frappe.get_list(
		"Lineside Bin", filters=filters, fields=list(BIN_FIELDS), order_by="name", limit_page_length=0
	)
	queues = frappe.get_list(
		"Material Queue", filters=filters, fields=list(QUEUE_FIELDS), order_by="name", limit_page_length=0
	)
	result = {"bins": bins, "queues": queues}
	if machine:
		result["summary"] = machine_summary(machine, bins, queues)
	return result


@frappe.whitelist()
def get_dispatch_list(queue: str) -> list[dict]:
	"""Material that may start now in one queue, in the order its dispatch rule picks. Entries still
	conditioning, past their queue-time limit, expired or on hold are left out."""
	from foames.foames_mes.material_flow import dispatch_list

	frappe.has_permission("Material Queue Entry", "read", throw=True)
	require_read("Material Queue", queue)
	rows = dispatch_list(queue)
	allowed = set(readable("Material Queue Entry", [r["name"] for r in rows]))
	return [r for r in rows if r["name"] in allowed]


@frappe.whitelist()
def get_material_readiness(machine: str, hours: float = 0) -> dict:
	"""Whether a machine has the material to run for the next `hours`: bins that run dry inside the
	window and queue entries ready to start. For schedulers and agents deciding what to start."""
	from foames.foames_mes.material_flow import material_readiness

	frappe.has_permission("Lineside Bin", "read", throw=True)
	frappe.has_permission("Material Queue Entry", "read", throw=True)
	require_read("Machine", machine)
	result = material_readiness(machine, float(hours or 0))
	# The verdict is the machine's, over every bin: hiding a dry bin from the caller must not turn
	# "short" into "ok". Only the rows are narrowed to what the caller may read.
	ok = result["ok"]
	bins = set(readable("Lineside Bin", [b["name"] for b in result["short"]]))
	queues = set(readable("Material Queue", sorted({e["queue"] for e in result["ready"]})))
	entries = set(
		readable("Material Queue Entry", [e["name"] for e in result["ready"] if e["queue"] in queues])
	)
	result["short"] = [b for b in result["short"] if b["name"] in bins]
	result["ready"] = [e for e in result["ready"] if e["queue"] in queues and e["name"] in entries]
	result["ok"] = ok
	return result


@frappe.whitelist(methods=["POST"])
def check_lineside_bin(
	bin: str,
) -> dict:  # skipcq: PYL-W0622 — `bin` is the whitelisted argument name callers send
	"""Read one bin's stock from the ERP and recompute its forecast now. Changes only the FoaMES record."""
	from foames.foames_mes.material_flow import refresh_bin

	frappe.has_permission("Lineside Bin", "write", doc=bin, throw=True)
	row = refresh_bin(bin)
	return {"status": row["assessment"]["status"], **row["assessment"], "dry_at": row["dry_at"]}
