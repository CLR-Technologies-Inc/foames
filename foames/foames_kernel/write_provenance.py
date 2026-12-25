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
- A write about a machine the reader may not read is treated as not found.
- The Write Audit Log entries are included only when the reader may read the Write Audit Log; a
  reader without it gets the chain as the Pending Write itself records it.
- The record the write concerns (an outbox posting) appears only when the reader may read it.
  Whatever is left out is counted in the Pending Write entity's `foames:withheld`.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import get_fullname, get_system_timezone, get_url

from foames.foames_kernel import provenance, record_scope
from foames.foames_kernel.access import NOT_FOUND, require_read

PENDING = "Pending Write"
AUDIT = "Write Audit Log"
MAX_ENTRIES = 1000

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


def collect(pending_write: str) -> dict:
	"""The records the export is built from, already narrowed to what the session user may read."""
	require_read(PENDING, pending_write)
	pending = frappe.db.get_value(PENDING, pending_write, list(PENDING_FIELDS), as_dict=True)
	if not pending:
		_not_found(pending_write)
	if pending.machine and not frappe.has_permission("Machine", "read", pending.machine):
		_not_found(pending_write)

	entries = None
	dropped = 0
	if frappe.has_permission(AUDIT, "read"):
		rows = frappe.get_list(
			AUDIT,
			filters={"pending_write": pending_write},
			fields=list(AUDIT_FIELDS),
			order_by="creation asc, name asc",
			limit_page_length=MAX_ENTRIES,
		)
		machines = {row.machine for row in rows if row.machine}
		allowed = {m for m in machines if frappe.has_permission("Machine", "read", m)}
		entries = record_scope.filter_rows(rows, allowed if machines else None)
		dropped = len(rows) - len(entries)

	reference_visible = _reference_visible(pending.reference_doctype, pending.reference_name)
	withheld = dropped + (1 if pending.reference_name and not reference_visible else 0)

	names = {}
	if pending.requested_by:
		names[pending.requested_by] = get_fullname(pending.requested_by)
	if pending.signed_by:
		names[pending.signed_by] = pending.signed_by_name or get_fullname(pending.signed_by)
	for row in entries or []:
		if row.user and row.user not in names:
			names[row.user] = row.full_name or row.user

	return {
		"pending": dict(pending),
		"entries": [dict(row) for row in entries] if entries is not None else None,
		"names": names,
		"reference_visible": reference_visible,
		"withheld": withheld,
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
