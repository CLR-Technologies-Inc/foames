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

"""A suggestion raised by the built-in rules or by an external agent, for a person to act on."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from foames.foames_kernel.access import NOT_FOUND, require_read


class AgentSuggestion(Document):
	def validate(self):
		if self.status in ("Accepted", "Dismissed", "Done") and not self.resolved_on:
			self.resolved_on = now_datetime()
			self.resolved_by = frappe.session.user
		if self.status == "Open":
			self.resolved_on = None
			self.resolved_by = None
		if not self.rule_key:
			self.rule_key = f"{self.agent or 'manual'}:{self.name or frappe.generate_hash(length=10)}"

	def on_update(self):
		if self.status == "Done" and self.credited_to:
			from foames.foames_mes.doctype.recognition.recognition import credit_idea

			credit_idea(self)


def _reference_denied(reference_doctype=None, reference_name=None, *, conceal=False) -> None:
	if conceal:
		message = _("Referenced record was not found or you may not access it")
	else:
		message = _(NOT_FOUND).format(_(reference_doctype), reference_name)
	frappe.throw(message, frappe.PermissionError)


def _require_reference_access(values, *, conceal=False) -> None:
	"""Require a complete, linkable reference that the session user may read and change."""
	reference_doctype = values.get("reference_doctype")
	reference_name = values.get("reference_name")
	if not reference_doctype and not reference_name:
		return
	if not reference_doctype or not reference_name:
		if conceal:
			_reference_denied(conceal=True)
		frappe.throw(
			_("Reference DocType and Reference Name must be provided together"), frappe.ValidationError
		)
	if not frappe.db.exists("DocType", reference_doctype):
		if conceal:
			_reference_denied(conceal=True)
		frappe.throw(
			_("{0} is not a valid Reference DocType").format(reference_doctype), frappe.ValidationError
		)
	meta = frappe.get_meta(reference_doctype)
	if meta.issingle or meta.istable:
		if conceal:
			_reference_denied(conceal=True)
		frappe.throw(
			_("{0} cannot be used as an Agent Suggestion reference").format(_(reference_doctype)),
			frappe.ValidationError,
		)
	if conceal:
		if not frappe.db.exists(reference_doctype, reference_name) or not frappe.has_permission(
			reference_doctype, "read", reference_name
		):
			_reference_denied(conceal=True)
	else:
		require_read(reference_doctype, reference_name)
	if not frappe.has_permission(reference_doctype, "write", reference_name):
		_reference_denied(reference_doctype, reference_name, conceal=conceal)


def _require_suggestion_access(doc, permission: str) -> None:
	if not doc.has_permission(permission):
		frappe.throw(_("Agent Suggestion was not found or you may not access it"), frappe.PermissionError)


def raise_suggestions(
	findings: list[dict], agent: str = "foames-rules", *, for_user: bool = False
) -> list[str]:
	"""Insert findings whose rule_key is not already open. A finding whose key belongs to a resolved
	suggestion reopens that suggestion with the new evidence. Returns the names created or reopened.
	When ``for_user`` is set, enforce the session user's access to each reference and exact duplicate,
	do not bypass save permissions, and include an authorized open duplicate in the result."""
	created = []
	for finding in findings:
		if for_user:
			_require_reference_access(finding)
		existing = frappe.db.get_value(
			"Agent Suggestion", {"rule_key": finding["rule_key"]}, ["name", "status"]
		)
		if existing and existing[1] == "Open" and not for_user:
			continue
		if existing:
			doc = frappe.get_doc("Agent Suggestion", existing[0])
			if for_user:
				_require_suggestion_access(doc, "read")
				_require_reference_access(doc, conceal=True)
			if existing[1] == "Open":
				if for_user:
					created.append(doc.name)
				continue
			if for_user:
				_require_suggestion_access(doc, "write")
			doc.update({**finding, "agent": agent, "status": "Open", "resolution": None})
		else:
			doc = frappe.get_doc({"doctype": "Agent Suggestion", "agent": agent, **finding})
		if isinstance(doc.evidence, dict | list):
			doc.evidence = frappe.as_json(doc.evidence)
		doc.save(ignore_permissions=not for_user)
		created.append(doc.name)
	return created
