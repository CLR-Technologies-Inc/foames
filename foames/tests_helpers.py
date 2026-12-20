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

"""Small builders shared by the integration tests."""

from contextlib import contextmanager
from unittest.mock import patch

import frappe


def make_machine(code, **overrides):
	"""An enabled machine with no counter rollover, or the existing one with that code."""
	if frappe.db.exists("Machine", code):
		return frappe.get_doc("Machine", code)
	values = {"doctype": "Machine", "code": code, "counter_rollover": 0}
	values.update(overrides)
	return frappe.get_doc(values).insert()


def make_reason(code, category="Unplanned", **overrides):
	if frappe.db.exists("Downtime Reason", code):
		return frappe.get_doc("Downtime Reason", code)
	values = {"doctype": "Downtime Reason", "code": code, "category": category}
	values.update(overrides)
	return frappe.get_doc(values).insert()


def make_user(email, *roles):
	"""A System User with exactly these roles."""
	if frappe.db.exists("User", email):
		user = frappe.get_doc("User", email)
		user.set("roles", [])
	else:
		user = frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": "FoaMES Test", "send_welcome_email": 0}
		)
	for role in roles:
		user.append("roles", {"role": role})
	if user.is_new():
		user.insert(ignore_permissions=True)
	else:
		user.save(ignore_permissions=True)
	return user


@contextmanager
def as_user(email):
	"""Run the block as another user, then return to Administrator."""
	previous = frappe.session.user
	frappe.set_user(email)  # nosemgrep
	try:
		yield
	finally:
		frappe.set_user(previous)  # nosemgrep


_ABSENT = object()


@contextmanager
def enforcing_roles():
	"""Run the block with frappe.only_for() checking roles.

	Frappe skips that check while it runs tests, so a test of a role-guarded method has to switch
	the test flag off around the call. Both flags are put back exactly as they were, including a
	flag that was never set, so every later test still runs with in_test on.

	frappe.flags is a _dict whose attribute reads are dict lookups: patch.object on it would delete
	the key on exit instead of restoring it, so the key is set and restored by hand."""
	flag = frappe.flags.get("in_test", _ABSENT)
	module_flag = getattr(frappe, "in_test", _ABSENT)
	frappe.flags["in_test"] = False
	if module_flag is not _ABSENT:
		frappe.in_test = False
	try:
		yield
	finally:
		if flag is _ABSENT:
			frappe.flags.pop("in_test", None)
		else:
			frappe.flags["in_test"] = flag
		if module_flag is not _ABSENT:
			frappe.in_test = module_flag


@contextmanager
def extra_hooks(**hooks):
	"""Add entries to the named hooks for the block, keeping every other hook as configured.

	Each value is a list of dotted paths (or, for dict hooks, a dict) appended to what hooks.py gives."""
	original = frappe.get_hooks

	def get_hooks(
		hook=None, default="_KEEP_DEFAULT_", app_name=None
	):  # skipcq: PYL-W0613 — mirrors frappe.get_hooks signature
		if hook in hooks:
			current = original(hook) if default == "_KEEP_DEFAULT_" else original(hook, default)
			extra = hooks[hook]
			if isinstance(extra, dict):
				merged = dict(current or {})
				for key, value in extra.items():
					merged[key] = list(merged.get(key, [])) + list(value)
				return merged
			return list(current or []) + list(extra)
		if default == "_KEEP_DEFAULT_":
			return original(hook) if hook else original()
		return original(hook, default)

	with patch.object(frappe, "get_hooks", side_effect=get_hooks):
		yield


@contextmanager
def fake_request(body: bytes, headers: dict | None = None):
	"""Make `frappe.request` carry this body and these headers for the block."""
	request = frappe._dict(
		get_data=lambda *a, **k: body, headers=headers or {}, method="POST"
	)  # skipcq: PYL-W0212 -- frappe._dict is Frappe's attribute-access dict; the underscore is historical
	previous = getattr(frappe.local, "request", None)
	frappe.local.request = request
	try:
		yield request
	finally:
		if previous is None:
			try:
				delattr(frappe.local, "request")
			except AttributeError:
				pass
		else:
			frappe.local.request = previous
