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

"""Maximo Settings: the site's connection to one Maximo server's REST/JSON (OSLC) API.

Everything the adapter and the read methods need lives here: the context root URL, the
authentication (an API key or MAXAUTH credentials, both Password fields read with
`get_password`), the timeout, and the entity mappings that say which object structure each
kernel reference type resolves to. There is no outbox: the reads are read-only.
"""

import frappe
from frappe import _
from frappe.model.document import Document

from foames.foames_adapters.maximo.client import (
	AUTH_APIKEY,
	AUTH_MAXAUTH,
	Connection,
	MaximoClient,
	MaximoError,
)
from foames.foames_adapters.maximo.entities import DEFAULT_ENTITIES, EntitySpec, spec_from_override


class MaximoSettings(Document):
	def validate(self):
		seen = set()
		for row in self.entity_mappings:
			if row.reference_type in seen:
				frappe.throw(
					_("Row {0}: {1} is mapped twice").format(row.idx, frappe.bold(row.reference_type))
				)
			seen.add(row.reference_type)
			try:
				spec_from_override(row.as_dict())
			except ValueError as e:
				frappe.throw(_("Row {0}: {1}").format(row.idx, str(e)))
		self.validate_connection()

	def auth_method_key(self) -> str:
		return AUTH_MAXAUTH if (self.auth_method or "") == "MAXAUTH" else AUTH_APIKEY

	def validate_connection(self):
		if not self.enabled:
			return
		url = (self.base_url or "").strip()
		if not url:
			frappe.throw(_("Set the base URL"))
		if not url.lower().startswith("https://"):
			frappe.throw(_("The base URL must use https://, or the credentials would travel unencrypted"))
		if self.auth_method_key() == AUTH_MAXAUTH:
			if not (self.username or "").strip():
				frappe.throw(_("Set the User Name"))
			if not self.get_password("password", raise_exception=False):
				frappe.throw(_("Set the Password"))
		elif not self.get_password("api_key", raise_exception=False):
			frappe.throw(_("Set the API Key"))

	def connection(self) -> Connection:
		return Connection(
			base_url=(self.base_url or "").strip(),
			auth_method=self.auth_method_key(),
			api_key=self.get_password("api_key", raise_exception=False) or "",
			username=(self.username or "").strip(),
			password=self.get_password("password", raise_exception=False) or "",
			timeout=float(self.timeout or 30),
			cafile=self.ca_bundle or None,
		)

	def client(self, transport=None) -> MaximoClient:
		return MaximoClient(self.connection(), transport=transport)

	def entity_specs(self) -> dict[str, EntitySpec]:
		specs = dict(DEFAULT_ENTITIES)
		for row in self.entity_mappings:
			specs[row.reference_type] = spec_from_override(row.as_dict())
		return specs

	@frappe.whitelist()
	def test_connection(self):
		"""Read one Asset row: proves the address, TLS trust, credentials and API access."""
		frappe.only_for("System Manager")
		# Checked here as well as on save: disabled settings skip the save-time check, and
		# this request carries the credentials.
		if not (self.base_url or "").strip().lower().startswith("https://"):
			frappe.throw(_("The base URL must use https://, or the credentials would travel unencrypted"))
		try:
			self.client().ping()
		except MaximoError as e:
			frappe.throw(str(e), title=_("Maximo connection failed"))
		return _("Connected to {0}").format(self.base_url)


def get_settings() -> MaximoSettings:
	return frappe.get_cached_doc("Maximo Settings")
