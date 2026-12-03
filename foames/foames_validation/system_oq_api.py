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

"""Site reads for the operational qualification of FoaMES as a computerized system: the accounts
for an access review, the role permission matrix, the security configuration checks, and the daily
check of interface flows, test accounts and the access review."""

from __future__ import annotations

import frappe
from frappe.utils import cint, get_url, getdate, nowdate

from foames.foames_validation import system_oq as so

FOAMES_ROLE_PREFIX = "FoaMES "


def _roles_by_user() -> dict[str, list[str]]:
	out: dict[str, list[str]] = {}
	for row in frappe.get_all(
		"Has Role", filters={"parenttype": "User"}, fields=["parent", "role"], limit_page_length=0
	):
		out.setdefault(row.parent, []).append(row.role)
	return out


def _test_accounts() -> set[str]:
	if not frappe.db.table_exists("Test Account"):
		return set()
	return set(frappe.get_all("Test Account", pluck="user", limit_page_length=0))


def account_rows(today=None, foames_only=True, reviewer=None, dormant_days=so.DEFAULT_DORMANT_DAYS):
	"""One dict per system user (FoaMES users and administrators only, unless `foames_only` is
	False): user, enabled, roles, last_login, api_key and flags."""
	today = getdate(today or nowdate())
	roles = _roles_by_user()
	tests = _test_accounts()
	rows = []
	for user in frappe.get_all(
		"User",
		filters={"user_type": "System User", "name": ("not in", ("Guest",))},
		fields=["name", "enabled", "last_login", "creation", "api_key"],
		order_by="name",
		limit_page_length=0,
	):
		user_roles = sorted(r for r in roles.get(user.name, []) if r not in ("All", "Guest", "Desk User"))
		relevant = any(r.startswith(FOAMES_ROLE_PREFIX) or r in so.PRIVILEGED_ROLES for r in user_roles)
		if foames_only and not relevant and user.name not in tests:
			continue
		record = {**user, "roles": user_roles, "api_key": bool(user.api_key)}
		rows.append(
			{
				"user": user.name,
				"enabled": cint(user.enabled),
				"roles": ", ".join(user_roles),
				"last_login": user.last_login,
				"api_key": 1 if user.api_key else 0,
				"flags": ", ".join(so.access_flags(record, today, tests, reviewer, dormant_days)),
			}
		)
	return rows


@frappe.whitelist()
def get_role_matrix(module_prefix: str = "FoaMES") -> list[dict]:
	"""Every permission rule on the FoaMES DocTypes, standard and customised: DocType, role,
	permission level and the rights it grants. The evidence an OQ compares with the approved matrix."""
	frappe.only_for(("System Manager", "FoaMES Quality", "FoaMES Policy Administrator"))
	doctypes = {
		d.name: d.module
		for d in frappe.get_all(
			"DocType",
			filters={"module": ("like", f"{module_prefix}%"), "istable": 0},
			fields=["name", "module"],
		)
	}
	rights = ("read", "write", "create", "delete", "submit", "cancel", "amend", "report", "export")
	rows = []
	for source in ("DocPerm", "Custom DocPerm"):
		if not frappe.db.table_exists(source):
			continue
		for p in frappe.get_all(
			source,
			filters={"parent": ("in", list(doctypes))},
			fields=["parent", "role", "permlevel", "if_owner", *rights],
			limit_page_length=0,
		):
			rows.append(
				{
					"doctype": p.parent,
					"module": doctypes[p.parent],
					"role": p.role,
					"permlevel": p.permlevel,
					"if_owner": cint(p.if_owner),
					"source": "Customised" if source == "Custom DocPerm" else "Standard",
					"rights": ", ".join(r for r in rights if cint(p.get(r))),
				}
			)
	customised = {r["doctype"] for r in rows if r["source"] == "Customised"}
	# Frappe uses the customised rules instead of the standard ones for a DocType that has any
	rows = [r for r in rows if r["source"] == "Customised" or r["doctype"] not in customised]
	return sorted(rows, key=lambda r: (r["doctype"], r["role"], r["permlevel"]))


def _single(doctype, field):
	try:
		return frappe.db.get_single_value(doctype, field)
	except Exception:
		return None


def site_facts(today=None) -> dict:
	"""What the security checks judge, read from the site."""
	today = getdate(today or nowdate())
	accounts = account_rows(today, foames_only=False)
	tests = _test_accounts()
	roles = _roles_by_user()
	enabled_users = {a["user"] for a in accounts if a["enabled"]}
	sign_off_roles = {_single("FoaMES Settings", "sign_off_role") or "FoaMES Supervisor"}
	if frappe.db.table_exists("Connector Write Policy"):
		sign_off_roles |= set(
			r
			for r in frappe.get_all("Connector Write Policy", pluck="sign_off_role", limit_page_length=0)
			if r
		)
	writable = (
		frappe.get_all("Connector Write Policy", filters={"read_only": 0}, pluck="name", limit_page_length=0)
		if frappe.db.table_exists("Connector Write Policy")
		else []
	)
	secret = None
	try:
		from frappe.utils.password import get_decrypted_password

		secret = get_decrypted_password(
			"Machine Data Settings", "Machine Data Settings", "webhook_secret", raise_exception=False
		)
	except Exception:
		secret = None
	admin = frappe.db.get_value("User", "Administrator", ["enabled", "last_login"], as_dict=True) or {}
	score = _single("System Settings", "minimum_password_score")
	return {
		"password_policy": bool(cint(_single("System Settings", "enable_password_policy"))),
		"minimum_password_score": cint(score) if score not in (None, "") else None,
		"two_factor": bool(cint(_single("System Settings", "enable_two_factor_auth"))),
		"session_expiry": _single("System Settings", "session_expiry"),
		"login_attempts": cint(_single("System Settings", "allow_consecutive_login_attempts")),
		"lockout_seconds": cint(_single("System Settings", "allow_login_after_fail")),
		"https": get_url().startswith("https://"),
		"webhook_secret_set": bool(secret),
		"read_only_mode": bool(cint(_single("FoaMES Settings", "read_only_mode"))),
		"signer_must_differ": bool(cint(_single("FoaMES Settings", "require_second_person"))),
		"writable_connectors": writable,
		"system_managers": sum(
			1 for u in enabled_users if "System Manager" in roles.get(u, []) and u != "Administrator"
		),
		"administrator_enabled": bool(cint(admin.get("enabled"))),
		"administrator_last_login": str(admin.get("last_login") or "") or None,
		"dormant_users": [
			a["user"] for a in accounts if so.DORMANT in a["flags"] or so.NEVER_LOGGED_IN in a["flags"]
		],
		"test_accounts_enabled": sorted(u for u in tests if u in enabled_users),
		"disabled_with_api_key": [a["user"] for a in accounts if so.DISABLED_WITH_KEY in a["flags"]],
		"policy_admins_who_sign": sorted(
			u
			for u in enabled_users
			if "FoaMES Policy Administrator" in roles.get(u, []) and sign_off_roles & set(roles.get(u, []))
		),
	}


@frappe.whitelist()
def run_security_checks() -> list[dict]:
	"""The security configuration checks, each Pass, Warning, Fail or Not Checked, with the
	IEC 62443-3-3, Part 11 or Annex 11 clause it serves."""
	frappe.only_for(("System Manager", "FoaMES Quality", "FoaMES Policy Administrator"))
	return so.security_checks(site_facts())


@frappe.whitelist()
def get_security_oq_criteria() -> list[dict]:
	"""Pass/Fail acceptance criteria for an OQ of the system's security, to copy into a protocol."""
	frappe.has_permission("Validation Protocol", "create", throw=True)
	return so.security_oq_criteria()


def check_system_oq(today=None) -> list[str]:
	"""Scheduled daily: refresh interface flow and test account statuses and raise suggestions for
	flows that failed or are due, test accounts left enabled, and an overdue access review."""
	from foames.foames_mes.doctype.agent_suggestion.agent_suggestion import raise_suggestions

	if not frappe.db.table_exists("Interface Flow"):
		return []
	today = getdate(today or nowdate())
	flows = frappe.get_all(
		"Interface Flow",
		fields=[
			"name",
			"title",
			"status",
			"retired",
			"last_result",
			"last_verified_on",
			"reverify_days",
			"changed_on",
			"test_method",
		],
		limit_page_length=0,
	)
	for f in flows:
		status = so.flow_status(f, today)
		if status != f.status:
			frappe.db.set_value("Interface Flow", f.name, "status", status, update_modified=False)
	accounts = []
	for a in frappe.get_all(
		"Test Account", fields=["name", "user", "expires_on", "enabled"], limit_page_length=0
	):
		enabled = cint(frappe.db.get_value("User", a.user, "enabled"))
		if enabled != cint(a.enabled):
			frappe.db.set_value("Test Account", a.name, "enabled", enabled, update_modified=False)
		accounts.append({**a, "enabled": enabled})
	last = frappe.get_all(
		"Access Review", filters={"docstatus": 1}, pluck="review_date", order_by="review_date desc", limit=1
	)
	found = so.findings(flows, accounts, last[0] if last else None, today)
	return raise_suggestions(found, agent="foames-validation")
