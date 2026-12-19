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

from foames.foames_mes.telemetry import BUILDING_POINT_READINGS, MACHINE_EVENTS, target_allowlist


class TelemetryCollectorSettings(Document):
	def validate(self):
		self.collector_id = (self.collector_id or "").strip()
		allowed = target_allowlist(self.allowed_targets)
		if not allowed:
			frappe.throw(_("At least one allowed target is required"))
		if "*" in allowed:
			frappe.throw(_("Telemetry collectors require explicit target ids; * is not allowed"))
		if self.audience == MACHINE_EVENTS:
			from foames.foames_mes.doctype.machine.machine import get_machine_by_source

			missing = [target for target in allowed if not get_machine_by_source(target)]
		elif self.audience == BUILDING_POINT_READINGS:
			missing = [
				target
				for target in allowed
				if not frappe.db.exists("Building Point", {"name": target, "disabled": 0})
			]
		else:
			frappe.throw(_("Choose a telemetry audience"))
		if missing:
			frappe.throw(
				_("These allowed targets are not enabled for the selected audience: {0}").format(
					", ".join(sorted(missing))
				)
			)
		self.allowed_targets = "\n".join(sorted(allowed))
