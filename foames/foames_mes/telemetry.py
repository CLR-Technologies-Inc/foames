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

"""Collector-scoped authorization for the MES and BMS telemetry webhooks."""

from __future__ import annotations

from dataclasses import dataclass

import frappe
from frappe.utils import add_to_date, get_datetime, now_datetime
from frappe.utils.password import get_decrypted_password

from foames.foames_mes.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, signature_digest, verify

MACHINE_EVENTS = "Machine Events"
BUILDING_POINT_READINGS = "Building Point Readings"
TELEMETRY_AUDIENCES = (MACHINE_EVENTS, BUILDING_POINT_READINGS)
WEBHOOK_ROLES = {"FoaMES Operator", "FoaMES Engineer", "System Manager"}


@dataclass(frozen=True)
class TelemetryAuthorisation:
	"""The target scope authenticated for one request; None means a permitted site user."""

	collector: str | None
	audience: str
	allowed_targets: frozenset[str] | None

	def allows(self, targets) -> bool:
		return self.allowed_targets is None or set(targets) <= self.allowed_targets


def target_allowlist(value: str | None) -> frozenset[str]:
	"""One exact target id per non-empty line."""
	return frozenset(line.strip() for line in (value or "").splitlines() if line.strip())


def machine_event_targets(events) -> set[str]:
	"""Targets selected by valid-looking event objects, including the accepted source_id alias."""
	targets = set()
	for raw in events or []:
		if isinstance(raw, dict):
			target = raw.get("machine") or raw.get("source_id")
			if target:
				targets.add(str(target))
	return targets


def building_point_targets(readings) -> set[str]:
	"""Targets selected by valid-looking readings, including the accepted point_id alias."""
	targets = set()
	for raw in readings or []:
		if isinstance(raw, dict):
			target = str(raw.get("point") or raw.get("point_id") or "").strip()
			if target:
				targets.add(target)
	return targets


def authorise_telemetry(body: bytes, audience: str) -> TelemetryAuthorisation | None:
	"""Authenticate a site user or resolve one unique collector credential and its target scope.

	The credential itself identifies the collector, so the existing timestamp/body wire signature
	remains compatible with deployed bridges. A secret reused by two enabled collectors is ambiguous
	and fails closed. The configured audience binds that credential to exactly one webhook.
	"""
	if frappe.session.user != "Guest":
		# A logged-in caller is authorised by role alone; a signature never stands in for one.
		if set(frappe.get_roles()) & WEBHOOK_ROLES:
			return TelemetryAuthorisation(None, audience, None)
		return None

	headers = frappe.request.headers if frappe.request else {}
	timestamp = headers.get(TIMESTAMP_HEADER)
	signature = headers.get(SIGNATURE_HEADER)
	tolerance = frappe.db.get_single_value("Machine Data Settings", "signature_tolerance_seconds") or 300
	rows = frappe.get_all(
		"Telemetry Collector Settings",
		filters={"disabled": 0},
		fields=[
			"name",
			"collector_id",
			"audience",
			"allowed_targets",
			"previous_secret_valid_until",
		],
		order_by="name asc",
		limit_page_length=0,
	)
	now = now_datetime()
	matches = []
	for row in rows:
		for secret in _active_secrets(row, now):
			if verify(secret, timestamp, body, signature, tolerance):
				matches.append(row)
				break
	if len(matches) != 1:
		return None
	collector = matches[0]
	allowed = target_allowlist(collector.allowed_targets)
	if collector.audience != audience or not allowed:
		return None
	if not _claim_signed_request(signature, tolerance):
		return None
	return TelemetryAuthorisation(collector.collector_id, collector.audience, allowed)


def _claim_signed_request(signature: str, tolerance_seconds: int) -> bool:
	"""Atomically retain one valid signature until every timestamp it could authenticate expires."""
	now = now_datetime()
	frappe.db.delete("FoaMES Webhook Request", {"expires_at": ("<", now)})
	# A timestamp up to one tolerance interval in the future is valid for another full interval.
	# The extra second covers verify()'s inclusive boundary.
	expires_at = add_to_date(now, seconds=2 * max(int(tolerance_seconds), 1) + 1)
	try:
		frappe.get_doc(
			{
				"doctype": "FoaMES Webhook Request",
				"request_digest": signature_digest(signature),
				"expires_at": expires_at,
			}
		).insert(ignore_permissions=True)
	except (frappe.DuplicateEntryError, frappe.UniqueValidationError):
		return False
	return True


def _active_secrets(row, now):
	current = _password(row.name, "webhook_secret")
	if current:
		yield current
	valid_until = row.previous_secret_valid_until
	if valid_until and get_datetime(valid_until) >= now:
		previous = _password(row.name, "previous_webhook_secret")
		if previous:
			yield previous


def _password(name: str, fieldname: str) -> str | None:
	try:
		return get_decrypted_password(
			"Telemetry Collector Settings", name, fieldname, raise_exception=False
		)
	except Exception:
		# Missing or unreadable credential state is never an authorization success.
		return None
