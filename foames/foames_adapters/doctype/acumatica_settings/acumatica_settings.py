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

"""Acumatica Settings: the site's connection to one Acumatica instance.

Everything the adapter and the read methods need lives here: the instance URL, the OAuth
client application and user credentials (secrets are Password fields, read with
`get_password`), the contract endpoint and version, the optional company, and the entity
mappings that say which contract entity each kernel reference type resolves to.
"""

import frappe
from frappe import _
from frappe.model.document import Document

from foames.foames_adapters.acumatica.entities import DEFAULT_ENTITIES, EntitySpec, spec_from_override
from foames.foames_adapters.acumatica.rest import (
	DEFAULT_ENDPOINT,
	DEFAULT_VERSION,
	AcumaticaError,
	Connection,
	RestClient,
)


class AcumaticaSettings(Document):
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
		if not (self.client_id or "").strip():
			frappe.throw(_("Set the OAuth client ID of the registered client application"))
		if not (self.username or "").strip():
			frappe.throw(_("Set the Acumatica user name"))
		if not (self.api_version or "").strip():
			frappe.throw(_("Set the contract API version, for example 26.200.001"))

	def connection(self) -> Connection:
		return Connection(
			instance_url=(self.instance_url or "").strip(),
			client_id=(self.client_id or "").strip(),
			client_secret=self.get_password("client_secret", raise_exception=False) or "",
			username=(self.username or "").strip(),
			password=self.get_password("password", raise_exception=False) or "",
			api_endpoint=(self.api_endpoint or DEFAULT_ENDPOINT).strip() or DEFAULT_ENDPOINT,
			api_version=(self.api_version or DEFAULT_VERSION).strip() or DEFAULT_VERSION,
			company=(self.company or "").strip(),
			scope=(self.scope or "").strip(),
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
		"""Fetch an access token and read the endpoint's OpenAPI schema: proves the address,
		the contract version, TLS trust and the credentials without guessing an entity."""
		frappe.only_for("System Manager")
		# Checked here as well as on save: disabled settings skip the save-time check, and
		# this request carries the credentials.
		if not (self.instance_url or "").strip().lower().startswith("https://"):
			frappe.throw(_("The instance URL must use https://, or the credentials would travel unencrypted"))
		try:
			schema = self.client().swagger()
		except AcumaticaError as e:
			frappe.throw(str(e), title=_("Acumatica connection failed"))
		if not schema:
			# A 404 here means the endpoint name or contract version is wrong.
			frappe.throw(
				_("Acumatica has no schema for this endpoint and version; check both"),
				title=_("Acumatica connection failed"),
			)
		return _("Connected to {0}").format(self.instance_url)


def get_settings() -> AcumaticaSettings:
	return frappe.get_cached_doc("Acumatica Settings")
