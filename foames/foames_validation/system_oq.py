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

"""Operational qualification of FoaMES as a computerized system. No Frappe dependency.

Known computerized-system validation practice (GAMP 5 second edition, 21 CFR Part 11, EU GMP Annex
11, PIC/S PI 011, IEC 62443-3-3):

- **Interfaces** (Annex 11 section 5): every flow of data into and out of the system is listed, with
  its source, target, mechanism and the data it carries, and is verified by a test before it is
  relied on and again after changes.
- **Access** (Part 11.10(d) and (g), Annex 11 section 12, IEC 62443-3-3 SR 1.1 to 1.4 and 2.1):
  accounts are personal, have only the roles they need, are reviewed periodically, and accounts of
  people who left or that are no longer used are disabled.
- **Test accounts** used during qualification are registered, expire, and are disabled before the
  system goes into productive use.
- **Security configuration** is checked against the site's policy (IEC 62443-3-3: SR 1.5
  authenticator management, SR 1.7 strength of password-based authentication, SR 1.11 unsuccessful
  login attempts, SR 2.6 remote session termination, SR 3.1 communication integrity, SR 5.2 zone
  boundary protection).

The rules here are the arithmetic and the checks; the site module reads the users, settings and
records they are applied to.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

# ----------------------------------------------------------------- interface flows

MECHANISMS = (
	"Signed Webhook",
	"MQTT",
	"Sparkplug B",
	"OPC UA",
	"BACnet/IP",
	"Modbus TCP",
	"Historian Bridge",
	"Adapter Outbox",
	"REST API",
	"MCP",
	"File Transfer",
	"Manual Entry",
	"Other",
)
VERIFIED, DUE, FAILED, NOT_VERIFIED, RETIRED = (
	"Verified",
	"Verification Due",
	"Failed",
	"Not Verified",
	"Retired",
)
DEFAULT_REVERIFY_DAYS = 365


def _day(value) -> date | None:
	if value in (None, ""):
		return None
	if isinstance(value, datetime):
		return value.date()
	if isinstance(value, date):
		return value
	return date.fromisoformat(str(value)[:10])


def flow_status(flow: dict, today) -> str:
	"""Where an interface flow stands: Retired, Not Verified, Failed (its latest check failed),
	Verification Due (its latest passing check is older than the interval, or the flow changed since)
	or Verified.

	`flow`: retired, last_result, last_verified_on, reverify_days, changed_on."""
	today = _day(today)
	if flow.get("retired"):
		return RETIRED
	result = flow.get("last_result")
	verified = _day(flow.get("last_verified_on"))
	if not result or not verified:
		return NOT_VERIFIED
	if result != "Pass":
		return FAILED
	changed = _day(flow.get("changed_on"))
	if changed and changed > verified:
		return DUE
	days = int(flow.get("reverify_days") or 0)
	if days > 0 and verified + timedelta(days=days) < today:
		return DUE
	return VERIFIED


def flow_problems(flow: dict) -> list[str]:
	"""What an interface flow's definition lacks before it can be verified."""
	problems = []
	for field, label in (
		("source_system", "the source system"),
		("target_system", "the target system"),
		("mechanism", "the mechanism"),
		("data_carried", "the data it carries"),
		("test_method", "how it is tested"),
	):
		if not (flow.get(field) or "").strip():
			problems.append(f"Name {label}")
	if flow.get("mechanism") and flow["mechanism"] not in MECHANISMS:
		problems.append(f"Unknown mechanism {flow['mechanism']!r}")
	if flow.get("writes_to_other_system") and not (flow.get("connector") or "").strip():
		problems.append(
			"A flow that writes to another system names the connector key its writes pass the read-only gate under"
		)
	return problems


# ------------------------------------------------------------------------ access

PRIVILEGED_ROLES = ("System Manager", "Administrator", "FoaMES Policy Administrator")
DEFAULT_DORMANT_DAYS = 90
DEFAULT_REVIEW_DAYS = 180
GENERIC_NAMES = ("admin", "test", "shared", "generic", "operator", "user", "guest", "temp", "demo", "service")

DORMANT, NEVER_LOGGED_IN, PRIVILEGED, TEST_ACCOUNT, GENERIC, NO_ROLES, DISABLED_WITH_KEY, SELF = (
	"Dormant",
	"Never Logged In",
	"Privileged",
	"Test Account",
	"Possibly Shared",
	"No Roles",
	"Disabled With API Key",
	"Reviewer's Own Account",
)
KEEP, CHANGE, DISABLE = "Keep", "Change Roles", "Disable"
DECISIONS = (KEEP, CHANGE, DISABLE)


def _local_part(email: str) -> str:
	return (email or "").split("@", 1)[0].lower()


def access_flags(
	user: dict,
	today,
	test_accounts: set[str] | None = None,
	reviewer: str | None = None,
	dormant_days: int = DEFAULT_DORMANT_DAYS,
) -> list[str]:
	"""What a reviewer should look at for one account.

	`user`: name, enabled, roles (list), last_login, creation, api_key (bool), user_type."""
	today = _day(today)
	flags = []
	name = user.get("name") or ""
	roles = list(user.get("roles") or [])
	if user.get("enabled"):
		last = _day(user.get("last_login"))
		if last is None:
			created = _day(user.get("creation"))
			if created is None or (today - created).days > dormant_days:
				flags.append(NEVER_LOGGED_IN)
		elif (today - last).days > dormant_days:
			flags.append(DORMANT)
		if any(r in PRIVILEGED_ROLES for r in roles):
			flags.append(PRIVILEGED)
		if not roles:
			flags.append(NO_ROLES)
		local = _local_part(name)
		if any(
			local == g
			or local.startswith(g + ".")
			or local.startswith(g + "-")
			or local.startswith(g + "_")
			or local.rstrip("0123456789") == g
			for g in GENERIC_NAMES
		):
			flags.append(GENERIC)
	elif user.get("api_key"):
		flags.append(DISABLED_WITH_KEY)
	if test_accounts and name in test_accounts and user.get("enabled"):
		flags.append(TEST_ACCOUNT)
	if reviewer and name == reviewer:
		flags.append(SELF)
	return flags


def review_problems(entries: list[dict], reviewer: str) -> list[str]:
	"""What stops an access review from being completed: an account with flags and no decision, a
	decision that is not one of Keep, Change Roles or Disable, a Keep on a flagged account without a
	reason, or a decision by the reviewer about their own account."""
	problems = []
	for e in entries:
		user = e.get("user")
		decision = e.get("decision")
		flags = (
			[f for f in (e.get("flags") or "").split(", ") if f]
			if isinstance(e.get("flags"), str)
			else list(e.get("flags") or [])
		)
		if decision and decision not in DECISIONS:
			problems.append(f"{user}: unknown decision {decision!r}")
		if flags and not decision:
			problems.append(f"{user}: flagged ({', '.join(flags)}) and needs a decision")
		if flags and decision == KEEP and not (e.get("reason") or "").strip():
			problems.append(f"{user}: keeping a flagged account needs a reason")
		if user == reviewer and decision:
			problems.append(
				f"{user}: a reviewer cannot decide on their own account; leave it to another reviewer"
			)
	return problems


# ------------------------------------------------------------------ test accounts


def test_account_problem(account: dict, today) -> str | None:
	"""Why a registered test account is a risk today, or None: still enabled after its expiry, or
	enabled with no expiry."""
	if not account.get("enabled"):
		return None
	expires = _day(account.get("expires_on"))
	if expires is None:
		return f"Test account {account.get('user')} is enabled and has no expiry date"
	if expires < _day(today):  # skipcq: TYP-052
		return f"Test account {account.get('user')} expired on {expires} and is still enabled"
	return None


# ----------------------------------------------------------------- security checks

PASS, FAIL, WARN, NA = "Pass", "Fail", "Warning", "Not Checked"


def _check(key, title, reference, result, detail):
	return {"key": key, "title": title, "reference": reference, "result": result, "detail": detail}


def security_checks(site: dict) -> list[dict]:
	"""Judge a site's security configuration. `site` holds what the site module read:

	password_policy (bool), minimum_password_score (int), two_factor (bool), session_expiry
	("HH:MM"), login_attempts (int), lockout_seconds (int), https (bool), webhook_secret_set (bool),
	read_only_mode (bool), signer_must_differ (bool), writable_connectors (list), system_managers
	(int), administrator_enabled (bool), administrator_last_login, dormant_users (list), test_accounts_enabled
	(list), disabled_with_api_key (list), policy_admins_who_sign (list).
	A value that is missing (None) gives Not Checked."""

	def has(key):
		return site.get(key) is not None

	out = []
	for site_key, key, title, reference, probe in _SECURITY_PROBES:
		if has(site_key):
			result, detail = probe(site)
			out.append(_check(key, title, reference, result, detail))
	for key, title, reference, values, result in (
		(
			"dormant",
			"No dormant accounts left enabled",
			"IEC 62443-3-3 SR 1.3",
			site.get("dormant_users"),
			WARN,
		),
		(
			"test-accounts",
			"No test accounts left enabled",
			"GAMP 5; Annex 11 section 12",
			site.get("test_accounts_enabled"),
			FAIL,
		),
		(
			"disabled-keys",
			"Disabled users hold no API keys",
			"IEC 62443-3-3 SR 1.5",
			site.get("disabled_with_api_key"),
			WARN,
		),
		(
			"policy-admin-signs",
			"Policy administrators do not also sign writes",
			"FoaMES authorization: three separate authorities",
			site.get("policy_admins_who_sign"),
			WARN,
		),
	):
		if values is None:
			continue
		out.append(
			_check(
				key,
				title,
				reference,
				result if values else PASS,
				", ".join(values[:20]) if values else "none",
			)
		)
	return out


def _password_policy(site: dict):
	score = site.get("minimum_password_score")
	ok = site["password_policy"] and (score or 0) >= 2
	return (
		PASS if ok else FAIL,
		f"policy {'on' if site['password_policy'] else 'off'}, minimum score {score}",
	)


def _two_factor(site: dict):
	return (
		PASS if site["two_factor"] else WARN,
		"enabled" if site["two_factor"] else "off; needed for access from untrusted networks",
	)


def _session_expiry(site: dict):
	text = str(site["session_expiry"] or "")
	try:
		hours = int(text.split(":")[0])
	except ValueError:
		hours = None
	return (
		NA if hours is None else (PASS if hours <= 12 else WARN),
		f"session expiry {text or 'not set'} (hours:minutes)",
	)


def _login_attempts(site: dict):
	attempts = site.get("login_attempts") or 0
	lock = site.get("lockout_seconds") or 0
	return (
		PASS if 0 < attempts <= 10 and lock > 0 else FAIL,
		f"{attempts} attempts allowed, then locked for {lock} seconds",
	)


def _https(site: dict):
	return (
		PASS if site["https"] else FAIL,
		"host name uses https" if site["https"] else "host name is not https",
	)


def _webhook_secret(site: dict):
	return (
		PASS if site["webhook_secret_set"] else WARN,
		"collector credential configured"
		if site["webhook_secret_set"]
		else "no telemetry collector credential: only logged-in users can post telemetry",
	)


def _read_only(site: dict):
	writable = site.get("writable_connectors") or []
	return (
		PASS if site["read_only_mode"] or not writable else WARN,
		"site-wide read-only mode on"
		if site["read_only_mode"]
		else f"connectors that write without sign-off: {', '.join(writable) or 'none'}",
	)


def _second_person(site: dict):
	return (
		PASS if site["signer_must_differ"] else FAIL,
		"enforced" if site["signer_must_differ"] else "the requester may sign their own write",
	)


def _admins(site: dict):
	count = site["system_managers"]
	return (PASS if count <= 3 else WARN, f"{count} enabled users have System Manager")


def _administrator(site: dict):
	return (
		WARN if site["administrator_enabled"] and site.get("administrator_last_login") else PASS,
		f"last login {site.get('administrator_last_login') or 'never'}",
	)


# key the site dict must hold -> (check key, title, reference, probe returning (result, detail))
_SECURITY_PROBES = (
	(
		"password_policy",
		"password-policy",
		"Password strength policy enforced",
		"IEC 62443-3-3 SR 1.7; Part 11.300",
		_password_policy,
	),
	(
		"two_factor",
		"two-factor",
		"Two-factor authentication available for users",
		"IEC 62443-3-3 SR 1.1 RE 2 (multifactor for untrusted networks)",
		_two_factor,
	),
	("session_expiry", "session-expiry", "Idle sessions end", "IEC 62443-3-3 SR 2.6", _session_expiry),
	(
		"login_attempts",
		"login-attempts",
		"Unsuccessful login attempts are limited",
		"IEC 62443-3-3 SR 1.11",
		_login_attempts,
	),
	("https", "https", "The site is served over HTTPS", "IEC 62443-3-3 SR 3.1, SR 4.1", _https),
	(
		"webhook_secret_set",
		"webhook-secret",
		"Machine-data webhook is signed",
		"IEC 62443-3-3 SR 3.1",
		_webhook_secret,
	),
	(
		"read_only_mode",
		"read-only",
		"Writes to other systems wait for sign-off",
		"IEC 62443-3-3 SR 5.2; FoaMES read-only mode",
		_read_only,
	),
	(
		"signer_must_differ",
		"second-person",
		"A write's requester cannot sign it off",
		"Part 11.10(g); Annex 11 section 12",
		_second_person,
	),
	(
		"system_managers",
		"admins",
		"Few full administrators",
		"IEC 62443-3-3 SR 2.1 (least privilege)",
		_admins,
	),
	(
		"administrator_enabled",
		"administrator",
		"The built-in Administrator account is not used day to day",
		"IEC 62443-3-3 SR 1.1 (unique identification)",
		_administrator,
	),
)


# ------------------------------------------------------------------------ findings


def findings(
	flows: list[dict], test_accounts: list[dict], last_review_on, today, review_days=DEFAULT_REVIEW_DAYS
) -> list[dict]:
	"""Agent Suggestion dicts for interface flows that failed or are due for verification, test
	accounts that should be disabled, and an access review that is overdue."""
	today = _day(today)
	out = []
	for f in flows:
		status = flow_status(f, today)
		if status not in (FAILED, DUE):
			continue
		out.append(
			{
				"rule_key": f"system-oq:flow:{f['name']}",
				"category": "Quality",
				"severity": "Warning",
				"title": f"Interface flow {f['name']} {'failed its check' if status == FAILED else 'needs verifying'}",
				"suggestion": f"Interface flow {f['name']} ({f.get('title') or ''}) is {status}. Run its test "
				f"({f.get('test_method') or 'see the flow'}) and record the result.",
				"reference_doctype": "Interface Flow",
				"reference_name": f["name"],
				"evidence": {"status": status, "last_verified_on": str(f.get("last_verified_on") or "")},
			}
		)
	for a in test_accounts:
		problem = test_account_problem(a, today)
		if problem:
			out.append(
				{
					"rule_key": f"system-oq:test-account:{a['name']}",
					"category": "Quality",
					"severity": "Critical",
					"title": problem,
					"suggestion": f"{problem}. Disable it, or set a new expiry with the reason.",
					"reference_doctype": "Test Account",
					"reference_name": a["name"],
					"evidence": {"user": a.get("user"), "expires_on": str(a.get("expires_on") or "")},
				}
			)
	last = _day(last_review_on)
	if last is None or (today - last).days > review_days:
		out.append(
			{
				"rule_key": "system-oq:access-review",
				"category": "Quality",
				"severity": "Warning",
				"title": "User access review is due",
				"suggestion": (
					f"The last completed access review was on {last}. "
					if last
					else "No access review has been completed. "
				)
				+ f"Review every account's roles at least every {review_days} days.",
				"reference_doctype": "Access Review",
				"reference_name": None,
				"evidence": {"last_review_on": str(last or "")},
			}
		)
	return out


# ----------------------------------------------------------------- security OQ rows

SECURITY_OQ_CRITERIA = [
	{
		"criterion": "Each person has their own account; no shared logins",
		"method": "Compare the user list with the staff list (IEC 62443-3-3 SR 1.1; Part 11.100)",
		"critical": 1,
	},
	{
		"criterion": "Roles match the approved role matrix",
		"method": "Export the Role Permission Matrix report and compare with the approved matrix",
		"critical": 1,
		"evidence_required": 1,
	},
	{
		"criterion": "A user without a role cannot open or change a protected record",
		"method": "Log in as a test user per role and try an action the role does not grant",
		"critical": 1,
	},
	{
		"criterion": "Locked out after repeated failed logins",
		"method": "Enter a wrong password until the limit and confirm the lockout (SR 1.11)",
	},
	{
		"criterion": "Idle session ends",
		"method": "Leave a session idle past the expiry and confirm a new login is needed (SR 2.6)",
	},
	{
		"criterion": "Audit trail records who changed what and when",
		"method": "Change a validated record and check its version history and the Write Audit Log (Part 11.10(e))",
		"critical": 1,
	},
	{
		"criterion": "A write to another system waits for a second person",
		"method": "Request a write as one user and confirm it is held until another signs it off",
		"critical": 1,
	},
	{
		"criterion": "Backup and restore",
		"method": "Restore a backup to a test site and compare record counts and a sample of records (Annex 11 section 7)",
		"evidence_required": 1,
	},
	{
		"criterion": "System Security Checks report has no Fail",
		"method": "Run the System Security Checks report and attach it",
		"evidence_required": 1,
	},
	{
		"criterion": "Test accounts disabled before go-live",
		"method": "Every Test Account is Disabled (Test Account list)",
		"critical": 1,
	},
]


def security_oq_criteria() -> list[dict]:
	"""Pass/Fail acceptance criteria for an OQ of the system's security, to copy into a protocol."""
	return [
		{
			"check_type": "Pass/Fail",
			"source": "Manual",
			"critical": 0,
			"evidence_required": 0,
			**row,
		}  # skipcq: TYP-050
		for row in SECURITY_OQ_CRITERIA
	]
