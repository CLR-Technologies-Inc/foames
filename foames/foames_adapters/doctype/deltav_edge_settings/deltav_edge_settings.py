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

"""DeltaV Edge Settings: the site's connection to one DeltaV Edge node.

Everything the adapter and the read methods need lives here: the Edge address, the login
method and credentials (the password is a Password field, read with `get_password`), the
DeltaV system name used to qualify graph paths, and the entity mappings that say which graph
objects each kernel reference type resolves to.
"""

import frappe
from frappe import _
from frappe.model.document import Document

from foames.foames_adapters.deltav_edge.entities import DEFAULT_ENTITIES, EntitySpec, spec_from_override
from foames.foames_adapters.deltav_edge.rest import (
	AUTH_DIRECTORY,
	AUTH_PROFILE,
	Connection,
	EdgeError,
	RestClient,
)


class DeltaVEdgeSettings(Document):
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
				frappe.throw(_("Row {0}: {1}").format(row.idx, e))
		self.validate_connection()

	def validate_connection(self):
		if not self.enabled:
			return
		url = (self.edge_url or "").strip()
		if not url:
			frappe.throw(_("Set the Edge URL"))
		if not url.lower().startswith("https://"):
			frappe.throw(
				_("The Edge URL must use https://, or the credentials would travel unencrypted")
			)
		if self.auth_method == AUTH_DIRECTORY and not (self.username or "").strip():
			frappe.throw(_("Active Directory sign-in needs the user name"))

	def connection(self) -> Connection:
		return Connection(
			edge_url=(self.edge_url or "").strip(),
			auth_method=self.auth_method or AUTH_PROFILE,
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
		"""Fetch a token and read the graph root: proves the address, TLS trust and credentials."""
		frappe.only_for("System Manager")
		try:
			self.client().get("graph")
		except EdgeError as e:
			frappe.throw(str(e), title=_("DeltaV Edge connection failed"))
		return _("Connected to {0}").format(self.edge_url)


def get_settings() -> DeltaVEdgeSettings:
	return frappe.get_cached_doc("DeltaV Edge Settings")
