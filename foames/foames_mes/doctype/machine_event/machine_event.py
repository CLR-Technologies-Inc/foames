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

"""An event reported by a machine, and what FoaMES does with it.

Processing happens after insert: a State event moves the machine's state and opens or closes
downtime; a Count event becomes a delta against the previous reading of the same counter; an Alarm
marks the machine Down. Every other event only refreshes the machine's last-seen time.

Other apps extend the processing through the `foames_machine_event_handlers` hook: each dotted
path is called with the processed event and its machine, after the steps above.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime

from foames.foames_mes.counters import counter_delta

STATES = ("Running", "Idle", "Down", "Setup", "Unknown")


class MachineEvent(Document):
	def validate(self):
		from foames.foames_unit_trace.doctype.unit_visit.unit_visit import set_unit_key

		set_unit_key(self, required=False)
		if self.event_type == "State":
			if self.state not in STATES:
				frappe.throw(_("A State event needs one of the states {0}").format(", ".join(STATES)))
		elif self.event_type == "Count":
			if self.counter_value is None:
				frappe.throw(_("A Count event needs the counter's running total"))
			self.counter_name = (self.counter_name or "good").lower()

	def after_insert(self):
		try:
			self.process()
		except Exception:
			# Keep the raw event; a bad event must never drop the ones after it.
			frappe.log_error(title=f"Machine Event {self.name}", message=frappe.get_traceback())
			self.db_set("processing_note", frappe.get_traceback()[-500:])

	def process(self):
		machine = frappe.get_doc("Machine", self.machine)
		# A System event is FoaMES's own inference, so it does not count as the machine reporting.
		seen = self.source != "System"
		if self.event_type == "State":
			machine.set_state(self.state, self.timestamp, seen=seen)
		elif self.event_type == "Count":
			# Compare with the latest reading already recorded, whatever its timestamp. A reading
			# that arrives after a later one is out of order and counts zero, so no interval is
			# counted twice.
			previous = frappe.db.get_value(
				"Machine Event",
				{
					"machine": self.machine,
					"event_type": "Count",
					"counter_name": self.counter_name,
					"name": ("!=", self.name),
				},
				["counter_value", "timestamp"],
				order_by="timestamp desc, creation desc",
				as_dict=True,
			)
			if previous and get_datetime(previous.timestamp) > get_datetime(self.timestamp):
				self.delta = 0
			else:
				self.delta = counter_delta(
					previous.counter_value if previous else None, self.counter_value, machine.counter_rollover
				)
			self.db_set("delta", self.delta, update_modified=False)
			if seen:
				machine.mark_seen(self.timestamp)
			if not machine.last_count_at or get_datetime(self.timestamp) > get_datetime(
				machine.last_count_at
			):
				machine.last_count_at = self.timestamp
			machine.db_update()
		elif self.event_type == "Alarm":
			machine.set_state("Down", self.timestamp, seen=seen)
		elif seen:
			machine.mark_seen(self.timestamp)
			machine.db_update()
		for handler in frappe.get_hooks("foames_machine_event_handlers") or []:
			frappe.get_attr(handler)(self, machine)
		self.db_set("processed", 1, update_modified=False)
