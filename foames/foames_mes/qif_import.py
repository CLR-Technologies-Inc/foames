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

"""Import a QIF results document as Measurement events on one machine.

POST to /api/method/foames.foames_mes.qif_import.import_qif_results with ``machine`` (the Machine
name) and either ``qif`` (the document text) or ``file_url`` (a File the caller may read, for
example one attached on the desk). ``unit_type`` (default Serial) says what a QIF serial number
names; ``timestamp`` dates measurements the file leaves undated; ``dry_run`` parses and returns
the events without storing them.

The events go through the same intake as every other machine event, so SPC, the unit trace and
the floor see them like any gauge reading, and importing a file twice stores each reading once.
The caller needs FoaMES Operator, FoaMES Engineer or System Manager and read access to the machine,
which must be enabled and the one its Source ID resolves to. A reading older than the machine's
last event leaves its Last Seen where it is.
The parsing is pure, in qif.py.
"""

import frappe
from frappe import _
from frappe.utils import cint

from foames.foames_kernel.access import require_read
from foames.foames_kernel.files import document_bytes
from foames.foames_mes import qif as qif_reader
from foames.foames_mes.api import record_events
from foames.foames_mes.doctype.machine.machine import get_machine_by_source
from foames.foames_mes.telemetry import WEBHOOK_ROLES


@frappe.whitelist(methods=["POST"])
def import_qif_results(
	machine: str,
	qif: str | None = None,
	file_url: str | None = None,
	unit_type: str = "Serial",
	name_prefix: str = "",
	timestamp: str | None = None,
	dry_run: int | str = 0,
) -> dict:
	if not set(frappe.get_roles()) & WEBHOOK_ROLES:
		frappe.throw(
			_("Importing QIF results needs FoaMES Operator, FoaMES Engineer or System Manager"),
			frappe.PermissionError,
		)
	require_read("Machine", machine)
	source_id = _event_source_id(machine)
	try:
		results = qif_reader.parse(document_bytes(qif, file_url, "qif"))
	except qif_reader.QifError as e:
		frappe.throw(_(str(e)))
	events = qif_reader.to_events(
		results,
		source_id=source_id,
		unit_type=unit_type or "Serial",
		timestamp=timestamp or None,
		name_prefix=name_prefix or "",
	)
	out = {"summary": results.summary(), "skipped": results.skipped}
	if cint(dry_run):
		out["events"] = events
		return out
	out.update(record_events(events, source="Manual"))
	return out


def _event_source_id(machine: str) -> str:
	"""The Source ID the event intake resolves back to this same, enabled Machine, so the readings
	land on the machine the caller was checked against."""
	source_id = frappe.db.get_value("Machine", machine, "source_id")
	if not source_id:
		frappe.throw(_("Machine {0} has no Source ID, so its events cannot be recorded").format(machine))
	if get_machine_by_source(source_id) != machine:
		frappe.throw(
			_("Machine {0} is disabled or its Source ID resolves to another machine").format(machine)
		)
	return source_id
