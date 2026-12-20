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

ROLES = (
	"FoaMES Engineer",
	"FoaMES Operator",
	"FoaMES Supervisor",
	"FoaMES Maintenance",
	"FoaMES Quality",
	"FoaMES Integration",
	"FoaMES Safety",
	# May weaken a Connector Write Policy (turn read-only off, change who signs off). Kept apart from
	# the roles that request, sign and execute writes.
	"FoaMES Policy Administrator",
)


def before_install():
	"""Create the FoaMES roles before the DocTypes that grant them permissions are synced."""
	for role in ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(
				ignore_permissions=True
			)
	# Deliberate commit: the roles must exist before the DocTypes that grant them are synced.
	frappe.db.commit()


def after_install():
	before_install()
	from foames.foames_mes.doctype.andon_call_type.andon_call_type import create_default_call_types

	create_default_call_types()

	from foames.foames_risk.register import create_defaults as create_default_risk_templates

	create_default_risk_templates()
	set_read_only_defaults(site_read_only=True)


def set_read_only_defaults(site_read_only: bool):
	"""Read-only mode for a new site: every connector reads only, and each write waits for an
	authorised operator's electronic sign-off until the plant approves the connector's writes."""
	values = {
		"read_only_mode": 1 if site_read_only else 0,
		"read_only_action": "Queue for sign-off",
		"new_connectors_read_only": 1,
		"sign_off_role": "FoaMES Supervisor",
		"require_second_person": 1,
		"gate_agent_suggestions": 0,
	}
	for field, value in values.items():
		frappe.db.set_single_value("FoaMES Settings", field, value)


def before_tests():
	"""The test site starts read-write, so the adapters' own tests exercise their send paths; the
	read-only tests turn the mode on for themselves."""
	after_install()
	frappe.db.set_single_value("FoaMES Settings", "read_only_mode", 0)
	frappe.db.set_single_value("FoaMES Settings", "new_connectors_read_only", 0)
	# The test runner starts each test in its own transaction; commit so the mode holds for all of them.
	frappe.db.commit()  # nosemgrep
