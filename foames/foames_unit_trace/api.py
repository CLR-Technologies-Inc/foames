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


"""Unit trace API: AI gateway log intake, unit visits, session links and a unit's trace.

Gateway intake: POST a list of LiteLLM StandardLoggingPayload entries (or {"calls": [...]}) to
/api/method/foames.foames_unit_trace.api.ingest_ai_calls as a user with the FoaMES Integration
role, using Frappe token authentication (Authorization: token <api key>:<api secret>).
"""

import json

import frappe
from frappe import _

from foames.foames_unit_trace import trace, units

INTAKE_ROLES = {"FoaMES Integration", "System Manager"}
TRACE_TOOL_DESCRIPTION = " ".join(
	[
		"Everything FoaMES recorded about one produced unit (a serial, batch, lot, container or work order):",
		"the machines it visited, each AI model call made about it with tokens, cost, latency and trace link,",
		"totals per model, and its measurements judged against each machine's own control limits and any",
		"spec limits. Reads only; shows only what the user may read.",
	]
)


@frappe.whitelist(methods=["POST"])
def ingest_ai_calls(calls: str | list | None = None) -> dict:
	if not INTAKE_ROLES & set(frappe.get_roles()):
		frappe.throw(_("Recording AI calls needs the FoaMES Integration role"), frappe.PermissionError)
	if calls is None:
		body = frappe.request.get_data() if frappe.request else b""
		try:
			data = json.loads(body or b"[]")
		except ValueError:
			frappe.throw(_("Body must be JSON"))
		calls = data.get("calls") if isinstance(data, dict) and "calls" in data else data
	elif isinstance(calls, str):
		calls = json.loads(calls)
	return trace.record_ai_calls(calls)


@frappe.whitelist(methods=["POST"])
def start_unit_visit(
	unit_type: str,
	unit_id: str,
	machine: str,
	at: str | None = None,
	job_reference: str | None = None,
	note: str | None = None,
) -> dict:
	"""A unit arrives at a machine. Needs create permission on Unit Visit."""
	return {"visit": trace.start_visit(unit_type, unit_id, machine, at, job_reference, note)}


@frappe.whitelist(methods=["POST"])
def end_unit_visit(unit_type: str, unit_id: str, machine: str | None = None, at: str | None = None) -> dict:
	"""A unit leaves a machine (or every machine when none is given)."""
	return {"ended": trace.end_visit(unit_type, unit_id, machine, at)}


@frappe.whitelist(methods=["POST"])
def link_ai_session(session_id: str, unit_type: str, unit_id: str, note: str | None = None) -> dict:
	"""Tie a chat conversation or agent session, and the calls it made, to a unit."""
	return {"link": trace.link_session(session_id, unit_type, unit_id, note)}


@frappe.whitelist()
def get_unit_trace(
	unit_type: str | None = None, unit_id: str | None = None, unit: str | None = None, limit: int = 200
) -> dict:
	"""A unit's machine visits, AI calls with token and cost totals, and its measurements judged
	against each machine's control limits. Pass unit_type and unit_id, or unit as 'serial:SN-1'.
	Shows only the records the user may read."""
	try:
		if unit:
			unit_type, unit_id = units.parse_unit_key(unit)
		return trace.unit_trace(unit_type, unit_id, limit)
	except units.UnitError as e:
		frappe.throw(_(str(e)))


def mcp_tools():
	"""The unit trace tools for the MCP server (the `foames_mcp_tools` hook). Reads only."""
	from foames.foames_mcp.protocol import Tool

	unit_type = {"type": "string", "description": "Unit type", "enum": list(units.UNIT_TYPES)}
	return [
		Tool(
			name="foames_get_unit_trace",
			title="Unit trace",
			description=TRACE_TOOL_DESCRIPTION,
			method="foames.foames_unit_trace.api.get_unit_trace",
			input_schema={
				"type": "object",
				"properties": {
					"unit": {
						"type": "string",
						"description": "The unit as type:id, for example serial:SN-0042",
					},
					"unit_type": unit_type,
					"unit_id": {"type": "string", "description": "Unit id, with unit_type"},
					"limit": {
						"type": "integer",
						"description": "Rows of each kind (at most 1000)",
						"minimum": 1,
						"maximum": 1000,
					},
				},
				"additionalProperties": False,
			},
		)
	]
