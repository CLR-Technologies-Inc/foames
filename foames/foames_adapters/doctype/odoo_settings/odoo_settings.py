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

"""Odoo Settings: the site's connection to one Odoo database.

Everything the adapter and the read methods need lives here: the instance URL, the
database name, the integration user's API key (a Password field, read with
`get_password`), and the model mappings that say which Odoo model each kernel reference
type resolves to.
"""

import frappe
from frappe import _
from frappe.model.document import Document

from foames.foames_adapters.odoo.entities import DEFAULT_MODELS, ModelSpec, spec_from_override
from foames.foames_adapters.odoo.rest import Connection, OdooError, RestClient


class OdooSettings(Document):
	def validate(self):
		seen = set()
		for row in self.model_mappings:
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
			frappe.throw(_("The instance URL must use https://, or the API key would travel unencrypted"))
		if not (self.database or "").strip():
			frappe.throw(_("Set the Odoo database name"))

	def connection(self) -> Connection:
		return Connection(
			instance_url=(self.instance_url or "").strip(),
			database=(self.database or "").strip(),
			api_key=self.get_password("api_key", raise_exception=False) or "",
			timeout=float(self.timeout or 30),
			cafile=self.ca_bundle or None,
		)

	def client(self, transport=None) -> RestClient:
		return RestClient(self.connection(), transport=transport)

	def model_specs(self) -> dict[str, ModelSpec]:
		specs = dict(DEFAULT_MODELS)
		for row in self.model_mappings:
			specs[row.reference_type] = spec_from_override(row.as_dict())
		return specs

	@frappe.whitelist()
	def test_connection(self):
		"""Read the user's own record count: proves the address, TLS trust, database name and
		API key without depending on any particular model being installed."""
		frappe.only_for("System Manager")
		# Checked here as well as on save: disabled settings skip the save-time check, and
		# this request carries the credentials.
		if not (self.instance_url or "").strip().lower().startswith("https://"):
			frappe.throw(_("The instance URL must use https://, or the API key would travel unencrypted"))
		try:
			self.client().search_read("res.users", domain=[["login", "!=", ""]], fields=["name"], limit=1)
		except OdooError as e:
			frappe.throw(str(e), title=_("Odoo connection failed"))
		return _("Connected to {0}").format(self.instance_url)


def get_settings() -> OdooSettings:
	return frappe.get_cached_doc("Odoo Settings")
