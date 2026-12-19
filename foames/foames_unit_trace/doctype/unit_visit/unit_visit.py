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
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime

from foames.foames_unit_trace.units import UnitError, normalise_id, normalise_type, unit_key


def set_unit_key(doc, required: bool = True):
	"""Normalise a document's unit_type and unit_id and set its unit_key; both or neither when optional."""
	if not required and not doc.get("unit_type") and not doc.get("unit_id"):
		doc.unit_key = None
		return
	try:
		doc.unit_type = normalise_type(doc.unit_type)
		doc.unit_id = normalise_id(doc.unit_id)
		doc.unit_key = unit_key(doc.unit_type, doc.unit_id)
	except UnitError as e:
		frappe.throw(_(str(e)))


class UnitVisit(Document):
	def validate(self):
		set_unit_key(self)
		if self.ended_on and get_datetime(self.ended_on) < get_datetime(self.started_on):
			frappe.throw(_("A visit cannot end before it starts"))
		if not self.ended_on:
			open_visit = frappe.db.get_value(
				"Unit Visit",
				{
					"unit_key": self.unit_key,
					"machine": self.machine,
					"ended_on": ("is", "not set"),
					"name": ("!=", self.name),
				},
			)
			if open_visit:
				frappe.throw(
					_("{0} is already on {1} in visit {2}; end that visit first").format(
						self.unit_key, self.machine, open_visit
					)
				)
