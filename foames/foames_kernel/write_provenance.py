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

"""W3C PROV export of one Pending Write, read with the reader's own permissions.

The mapping is pure and lives in `provenance.py`. This module reads the records and decides what the
reader may see, so a provenance chain never shows more than its parts:

- The reader needs read on the Pending Write. A missing record and one the reader may not read give
  the same error.
- A write about a machine the reader may not read is treated as not found. A machine that was
  deleted since stays readable only for a reader with read on Machine and no User Permissions.
- The Write Audit Log entries are included only when the reader may read the Write Audit Log; a
  reader without it gets the chain as the Pending Write itself records it.
- The record the write concerns (an outbox posting) appears only when the reader may read it.
  Whatever is left out is counted in the Pending Write entity's `foames:withheld`.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.permissions import get_user_permissions
from frappe.utils import get_fullname, get_system_timezone, get_url

from foames.foames_kernel import provenance, record_scope
from foames.foames_kernel.access import NOT_FOUND, require_read

PENDING = "Pending Write"
AUDIT = "Write Audit Log"

PENDING_FIELDS = (
	"name",
	"status",
	"connector",
	"kind",
	"action",
	"requested_by",
	"requested_at",
	"request_source",
	"reference_doctype",
	"reference_name",
	"work_order",
	"job_card",
	"process_run",
	"machine",
	"sequence_group",
	"summary",
	"payload_hash",
	"signed_by",
	"signed_by_name",
	"signed_at",
	"signature_meaning",
	"signature_reason",
	"signature_hash",
	"result",
	"error",
)
AUDIT_FIELDS = (
	"name",
	"event",
	"timestamp",
	"user",
	"full_name",
	"reason",
	"machine",
	"entry_hash",
	"previous_hash",
)


def _not_found(name: str):
	frappe.throw(_(NOT_FOUND).format(_(PENDING), name or ""), frappe.PermissionError)


def _reference_visible(doctype: str | None, name: str | None) -> bool:
	# An unknown DocType (one removed with its app) is treated as unreadable.
	if not (doctype and name and frappe.db.exists("DocType", doctype)):
		return False
	return bool(frappe.db.exists(doctype, name) and frappe.has_permission(doctype, "read", name))


def _audit_entries(pending_write: str) -> tuple[list[dict] | None, int]:
	"""The write's audit entries the session user may read, and how many were dropped; None when
	the user may not read the Write Audit Log at all."""
	if not frappe.has_permission(AUDIT, "read"):
		return None, 0
	rows = frappe.get_list(
		AUDIT,
		filters={"pending_write": pending_write},
		fields=list(AUDIT_FIELDS),
		order_by="creation asc, name asc",
		limit_page_length=0,  # every entry: a partial page would drop the sign-off and outcome
	)
	machines = {row.machine for row in rows if row.machine}
	if not machines:
		return [dict(row) for row in rows], 0
	allowed = {m for m in machines if _machine_readable(m)}
	kept = record_scope.filter_rows(rows, allowed)
	return [dict(row) for row in kept], len(rows) - len(kept)


def _machine_readable(machine: str) -> bool:
	"""True when the session user may read `machine`. A write keeps the machine's name after the
	Machine record is deleted. A deleted machine's links can no longer be checked, so it stays
	readable only for a reader with read on Machine and no User Permissions at all."""
	if frappe.db.exists("Machine", machine):
		return bool(frappe.has_permission("Machine", "read", machine))
	return bool(frappe.has_permission("Machine", "read")) and not get_user_permissions(frappe.session.user)


def _full_names(pending: dict, entries: list[dict] | None) -> dict[str, str]:
	names = {}
	if pending.get("requested_by"):
		names[pending["requested_by"]] = get_fullname(pending["requested_by"])
	if pending.get("signed_by"):
		names[pending["signed_by"]] = pending.get("signed_by_name") or get_fullname(pending["signed_by"])
	for row in entries or []:
		user = row.get("user")
		if user and user not in names:
			names[user] = row.get("full_name") or user
	return names


def collect(pending_write: str) -> dict:
	"""The records the export is built from, already narrowed to what the session user may read."""
	require_read(PENDING, pending_write)
	pending = frappe.db.get_value(PENDING, pending_write, list(PENDING_FIELDS), as_dict=True)
	if not pending or (pending.machine and not _machine_readable(pending.machine)):
		_not_found(pending_write)
	entries, dropped = _audit_entries(pending_write)
	reference_visible = _reference_visible(pending.reference_doctype, pending.reference_name)
	hidden_reference = 1 if pending.reference_name and not reference_visible else 0
	return {
		"pending": dict(pending),
		"entries": entries,
		"names": _full_names(pending, entries),
		"reference_visible": reference_visible,
		"withheld": dropped + hidden_reference,
	}


@frappe.whitelist()
def get_write_provenance(pending_write: str, fmt: str = provenance.PROV_JSON):
	"""One Pending Write as a W3C PROV document, from request to signature to result.

	`fmt` is `prov-json` (the default, returned as a JSON object) or `prov-n` (returned as text).
	Read-only: it changes nothing and logs nothing. Needs read on Pending Write; the Write Audit Log
	entries are included for readers who may read the log."""
	try:
		fmt = provenance.normalise_format(fmt)
	except ValueError as exc:
		frappe.throw(str(exc))
	records = collect(pending_write)
	document = provenance.write_provenance(
		records["pending"],
		records["entries"],
		site_url=get_url(),
		tz=get_system_timezone(),
		names=records["names"],
		reference_visible=records["reference_visible"],
		withheld=records["withheld"],
	)
	return provenance.render(document, fmt)
