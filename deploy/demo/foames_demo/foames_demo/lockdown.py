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

"""Guard rails for a public FoaMES demo that many people share through one published login.

`apply` runs after install and after every reset. It creates the shared account with FoaMES roles
and no administrative role, turns self sign-up and outgoing email off, limits uploads, and keeps
the Administrator account to the server itself. The hooks in hooks.py keep those settings in force
while visitors use the site.
"""

from __future__ import annotations

import os

DEMO_USER = "demo@example.com"
DEMO_USERNAME = "demo"
DEMO_PASSWORD = "demo"  # Published on purpose: the login page shows it to every visitor.

# Roles that let a visitor explore and change FoaMES records. Administrative roles (System
# Manager, FoaMES Policy Administrator) and the machine-to-machine FoaMES Integration role stay off.
DEMO_ROLES = (
	"FoaMES Engineer",
	"FoaMES Operator",
	"FoaMES Supervisor",
	"FoaMES Maintenance",
	"FoaMES Quality",
	"FoaMES Safety",
)
BLOCKED_ROLES = frozenset(
	{"Administrator", "System Manager", "FoaMES Policy Administrator", "FoaMES Integration"}
)

# File types a visitor may upload. Pictures, PDFs and the text formats FoaMES imports. Markup that
# a browser would run (HTML, SVG) and executables are refused.
ALLOWED_EXTENSIONS = ("pdf", "png", "jpg", "jpeg", "gif", "webp", "csv", "txt", "json", "xml")
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
LOCAL_FILE_PREFIXES = ("/files/", "/private/files/")

NOTICE = (
	"Do not upload sensitive data. Uploads and changes are deleted periodically. "
	"This server has limited resources and is not representative of real-world performance."
)


def file_extension(file_name: str | None) -> str:
	"""The lower-case extension of `file_name`, without the dot, or an empty string."""
	name = (file_name or "").rsplit("/", 1)[-1]
	return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def upload_problem(file_name: str | None, file_url: str | None, size: int | None) -> str | None:
	"""Why a visitor's file is refused, or None when it may stay. Pure, so it is tested without a site."""
	if file_url and not file_url.startswith(LOCAL_FILE_PREFIXES):
		return "Links to files on other sites are turned off in this demo."
	extension = file_extension(file_name or file_url)
	if extension not in ALLOWED_EXTENSIONS:
		return "This demo accepts only these file types: " + ", ".join(ALLOWED_EXTENSIONS) + "."
	if size and size > MAX_UPLOAD_BYTES:
		return "Files in this demo are limited to 2 MB."
	return None


def demo_site_config() -> dict:
	"""Site configuration the demo needs. The init script writes it with `bench set-config`."""
	return {
		"mute_emails": 1,
		"max_file_size": MAX_UPLOAD_BYTES,
		"developer_mode": 0,
		"allow_tests": 0,
		# Per-visitor request limits live in nginx, keyed on each visitor's address. Frappe's own
		# rate_limit is one budget for the whole site, so the demo leaves it unset.
		"foames_demo": 1,
	}


def write_site_config() -> None:
	"""Write `demo_site_config` and the public address into this site's site_config.json."""
	from frappe.installer import update_site_config

	config = demo_site_config()
	url = os.environ.get("DEMO_URL")
	if url:
		config["host_name"] = url
	for key, value in config.items():
		update_site_config(key, value)


# Site side ---------------------------------------------------------------------------------------


def _is_privileged_session() -> bool:
	import frappe

	return (
		frappe.session.user == "Administrator"
		or bool(frappe.flags.in_install)
		or bool(frappe.flags.foames_demo_setup)
	)


def refuse_password_change(*args, **kwargs):
	import frappe
	from frappe import _

	frappe.throw(_("Passwords cannot be changed or reset on the public demo."), frappe.PermissionError)


def refuse_sign_up(*args, **kwargs):
	import frappe
	from frappe import _

	frappe.throw(
		_("Sign-up is turned off on the public demo. Use the shared demo login."), frappe.PermissionError
	)


def protect_demo_user(doc, _method=None):
	"""Only the server may change the shared account: its roles, password and profile stay fixed."""
	import frappe
	from frappe import _

	if _is_privileged_session():
		return
	if doc.name in (DEMO_USER, "Administrator", "Guest") or doc.is_new():
		frappe.throw(_("User accounts cannot be changed on the public demo."), frappe.PermissionError)
	if BLOCKED_ROLES & {row.role for row in doc.get("roles") or []}:
		frappe.throw(_("Administrative roles cannot be granted on the public demo."), frappe.PermissionError)


def refuse_user_rename(doc, _method=None, *_args, **_kwargs):
	"""Renaming would move an account out from under protect_demo_user, so only the server renames."""
	import frappe
	from frappe import _

	if _is_privileged_session():
		return
	frappe.throw(_("User accounts cannot be renamed on the public demo."), frappe.PermissionError)


def check_upload(doc, _method=None):
	import frappe
	from frappe import _

	if _is_privileged_session():
		return
	problem = upload_problem(doc.file_name, doc.file_url, doc.file_size)
	if problem:
		frappe.throw(_(problem), frappe.ValidationError)


def _set_single(doctype: str, values: dict) -> None:
	"""Set the fields of a single DocType that exist in this Frappe version; skip the rest."""
	import frappe

	meta = frappe.get_meta(doctype)
	for field, value in values.items():
		if meta.has_field(field):
			frappe.db.set_single_value(doctype, field, value)


def _mark_setup_complete() -> None:
	import frappe

	_set_single("System Settings", {"setup_complete": 1})
	# Frappe v16 records setup per installed app.
	if frappe.db.has_column("Installed Application", "is_setup_complete"):
		frappe.db.sql("update `tabInstalled Application` set is_setup_complete = 1")  # nosemgrep


def _ensure_demo_user() -> None:
	import frappe
	from frappe.utils.password import update_password

	if frappe.db.exists("User", DEMO_USER):
		user = frappe.get_doc("User", DEMO_USER)
	else:
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": DEMO_USER,
				"first_name": "Demo",
				"last_name": "Visitor",
				"send_welcome_email": 0,
				"user_type": "System User",
			}
		)
	user.username = DEMO_USERNAME
	user.enabled = 1
	user.set("roles", [{"role": role} for role in DEMO_ROLES if frappe.db.exists("Role", role)])
	if user.meta.has_field("default_workspace") and frappe.db.exists("Workspace", "Coffee Demo"):
		user.default_workspace = "Coffee Demo"
	user.flags.ignore_password_policy = True
	if user.is_new():
		user.insert(ignore_permissions=True)
	else:
		user.save(ignore_permissions=True)
	update_password(DEMO_USER, DEMO_PASSWORD, logout_all_sessions=False)


def _restrict_administrator() -> None:
	"""The Administrator signs in only from the server itself; visitors never reach that address."""
	import frappe

	frappe.db.set_value("User", "Administrator", "restrict_ip", "127.0.0.1")


def apply() -> None:
	"""Put the demo's settings in place. Safe to run again."""
	import frappe

	frappe.flags.foames_demo_setup = True
	try:
		_mark_setup_complete()
		_set_single(
			"System Settings",
			{
				"allow_login_using_user_name": 1,
				"login_with_email_link": 0,
				"enable_password_policy": 0,
				# The shared password is public, so lockout only lets a visitor lock everyone out;
				# zero turns Frappe's per-account and per-address lockout off. nginx still limits
				# sign-in attempts per address.
				"allow_consecutive_login_attempts": 0,
				"allowed_file_extensions": "\n".join(ext.upper() for ext in ALLOWED_EXTENSIONS),
				"time_zone": os.environ.get("DEMO_TIME_ZONE") or "Pacific/Honolulu",
			},
		)
		_set_single("Website Settings", {"disable_signup": 1, "home_page": "login"})
		# FoaMES's own default: connectors read only, writes wait for a person's sign-off.
		_set_single("FoaMES Settings", {"read_only_mode": 1, "new_connectors_read_only": 1})
		for account in frappe.get_all("Email Account", pluck="name"):
			frappe.db.set_value("Email Account", account, {"enable_outgoing": 0, "enable_incoming": 0})
		_ensure_demo_user()
		_restrict_administrator()
		frappe.db.commit()  # nosemgrep
	finally:
		frappe.flags.foames_demo_setup = False
