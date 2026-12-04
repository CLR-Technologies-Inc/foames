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

"""Give protocols and executions from before subject types their Subject Type and Subject: IQ, OQ and
PQ are about their machine, PPQ and CPV about their process."""

import frappe


def execute():
	for doctype in ("Validation Protocol", "Validation Execution"):
		if not frappe.db.table_exists(doctype):
			continue
		for row in frappe.get_all(
			doctype,
			filters={"subject": ("is", "not set")},
			fields=["name", "protocol_type", "machine", "process_name", "subject_type"],
		):
			if row.protocol_type in ("PPQ", "CPV"):
				values = {"subject": row.process_name}
			else:
				values = {"subject_type": row.subject_type or "Machine", "subject": row.machine}
			frappe.db.set_value(doctype, row.name, values, update_modified=False)
