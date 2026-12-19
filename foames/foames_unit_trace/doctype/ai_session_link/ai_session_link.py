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
from frappe.model.document import Document

from foames.foames_unit_trace.doctype.unit_visit.unit_visit import set_unit_key

# A session link never overrides a unit the request named itself.
RELINKABLE = ("Session", "Machine Visit", "Ambiguous", "Unresolved")


class AISessionLink(Document):
	def validate(self):
		self.session_id = (self.session_id or "").strip()
		set_unit_key(self)

	def on_update(self):
		"""Tie the session's calls recorded so far to the unit."""
		relink_calls(self.session_id, self.unit_type, self.unit_id, self.unit_key)


def relink_calls(session_id: str, unit_type: str, unit_id: str, unit_key: str) -> None:
	"""Move a session's calls to its linked unit, leaving calls that named their own unit alone."""
	call = frappe.qb.DocType("AI Call Record")
	(
		frappe.qb.update(call)
		.set(call.unit_type, unit_type)
		.set(call.unit_id, unit_id)
		.set(call.unit_key, unit_key)
		.set(call.unit_resolution, "Session")
		.where((call.session_id == session_id) & call.unit_resolution.isin(RELINKABLE))
	).run()
