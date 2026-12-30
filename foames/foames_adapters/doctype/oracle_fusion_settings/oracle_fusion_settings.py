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

"""Oracle Fusion Settings: the site's connection to one Fusion Cloud pod.

Everything the adapter and the read methods need lives here: the pod URL, the REST
resource version, the authentication mode and credentials (secrets are Password
fields, read with `get_password`), the CA bundle, and the entity mappings that say
which Fusion resource each kernel reference type resolves to.
"""

import frappe
from frappe import _
from frappe.model.document import Document

from foames.foames_adapters.oracle_fusion.entities import DEFAULT_ENTITIES, EntitySpec, spec_from_override
from foames.foames_adapters.oracle_fusion.rest import (
	AUTH_OAUTH2,
	DEFAULT_VERSION,
	Connection,
	FusionError,
	RestClient,
)


class OracleFusionSettings(Document):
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

	def validate_connection(self):
		if not self.enabled:
			return
		url = (self.instance_url or "").strip()
		if not url:
			frappe.throw(_("Set the instance URL"))
		if not url.lower().startswith("https://"):
			frappe.throw(_("The instance URL must use https://, or the credentials would travel unencrypted"))
		if ((self.auth_method or "").strip() or AUTH_OAUTH2) == AUTH_OAUTH2:
			self._validate_oauth()
		else:
			self._validate_basic()
		if not (self.api_version or "").strip():
			frappe.throw(_("Set the REST resource version, for example 11.13.18.05"))

	def _validate_oauth(self):
		if not (self.client_id or "").strip():
			frappe.throw(_("Set the OAuth client ID, or switch Authentication to HTTP Basic"))
		token_url = (self.token_url or "").strip()
		if not token_url:
			frappe.throw(_("Set the OAuth token URL, the pod's IDCS /oauth2/v1/token endpoint"))
		if not token_url.lower().startswith("https://"):
			frappe.throw(
				_("The OAuth token URL must use https://, or the credentials would travel unencrypted")
			)

	def _validate_basic(self):
		if not (self.username or "").strip():
			frappe.throw(_("Set the integration user name for HTTP Basic authentication"))

	def connection(self) -> Connection:
		return Connection(
			instance_url=(self.instance_url or "").strip(),
			api_version=(self.api_version or DEFAULT_VERSION).strip() or DEFAULT_VERSION,
			auth_method=(self.auth_method or AUTH_OAUTH2).strip() or AUTH_OAUTH2,
			client_id=(self.client_id or "").strip(),
			client_secret=self.get_password("client_secret", raise_exception=False) or "",
			token_url=(self.token_url or "").strip(),
			scope=(self.scope or "").strip(),
			username=(self.username or "").strip(),
			password=self.get_password("password", raise_exception=False) or "",
			timeout=float(self.timeout or 30),
			cafile=self.ca_bundle or None,
		)

	def client(self, transport=None) -> RestClient:
		return RestClient(self.connection(), transport=transport)

	def entity_specs(self) -> dict[str, EntitySpec]:
		specs = dict(DEFAULT_ENTITIES)
		for row in self.entity_mappings:
			specs[row.reference_type] = spec_from_override(row.as_dict())
		return specs

	@frappe.whitelist()
	def test_connection(self):
		"""Authenticate and read one item row: proves the address, TLS trust, credentials
		and resource version without depending on any particular record existing."""
		frappe.only_for("System Manager")
		# Checked here as well as on save: disabled settings skip the save-time check, and
		# this request carries the credentials.
		if not (self.instance_url or "").strip().lower().startswith("https://"):
			frappe.throw(_("The instance URL must use https://, or the credentials would travel unencrypted"))
		token_url = (self.token_url or "").strip()
		if token_url and not token_url.lower().startswith("https://"):
			frappe.throw(
				_("The OAuth token URL must use https://, or the credentials would travel unencrypted")
			)
		try:
			item = self.entity_specs().get("Item")
			self.client().find(item.entity if item else "itemsV2", limit=1)
		except FusionError as e:
			frappe.throw(str(e), title=_("Fusion connection failed"))
		return _("Connected to {0}").format(self.instance_url)


def get_settings() -> OracleFusionSettings:
	return frappe.get_cached_doc("Oracle Fusion Settings")
