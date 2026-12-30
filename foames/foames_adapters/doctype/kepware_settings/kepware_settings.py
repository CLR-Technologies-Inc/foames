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

"""Kepware Settings: the site's connection to one Kepware server's Configuration API.

Everything the read methods need lives here: the base URL (the HTTPS port is part of
it), the API version, authentication (secrets are Password fields, read with
`get_password`), the CA bundle, and the timeout. There is no entity mapping: the
reads walk the project tree as the server reports it.
"""

import frappe
from frappe import _
from frappe.model.document import Document

from foames.foames_adapters.kepware.client import (
	AUTH_BASIC,
	AUTH_BEARER,
	ConfigClient,
	KepwareError,
)

AUTH_BEARER_TOKEN = "Bearer Token"  # the Select option; the client constant is AUTH_BEARER


class KepwareSettings(Document):
	def auth_method_key(self) -> str:
		return AUTH_BEARER if (self.auth_method or "") == AUTH_BEARER_TOKEN else AUTH_BASIC

	def validate_connection(self):
		if not self.enabled:
			return
		url = (self.base_url or "").strip()
		if not url:
			frappe.throw(_("Set the base URL"))
		if not url.lower().startswith("https://"):
			frappe.throw(_("The base URL must use https://, or the credentials would travel unencrypted"))
		if self.auth_method_key() == AUTH_BASIC and not (self.username or "").strip():
			frappe.throw(_("Set the user name for Basic authentication"))
		if not (self.api_version or "").strip():
			frappe.throw(_("Set the API version, for example v1"))

	def validate(self):
		self.validate_connection()

	def client(self, transport=None) -> ConfigClient:
		return ConfigClient(
			base_url=(self.base_url or "").strip(),
			auth_method=self.auth_method_key(),
			username=(self.username or "").strip(),
			password=self.get_password("password", raise_exception=False) or "",
			token=self.get_password("token", raise_exception=False) or "",
			api_version=(self.api_version or "v1").strip() or "v1",
			timeout=float(self.timeout or 30),
			cafile=self.ca_bundle or None,
			transport=transport,
		)

	@frappe.whitelist()
	def test_connection(self):
		"""Read the project root: proves the address, TLS trust and credentials."""
		frappe.only_for("System Manager")
		# Checked here as well as on save: disabled settings skip the save-time check, and
		# this request carries the credentials.
		if not (self.base_url or "").strip().lower().startswith("https://"):
			frappe.throw(_("The base URL must use https://, or the credentials would travel unencrypted"))
		try:
			project = self.client().project()
		except KepwareError as e:
			frappe.throw(str(e), title=_("Kepware connection failed"))
		name = (project or {}).get("common.ALLTYPES_NAME") if isinstance(project, dict) else None
		message = _("Connected to {0}").format(self.base_url)
		return message + " " + str(name) if name else message


def get_settings() -> KepwareSettings:
	return frappe.get_cached_doc("Kepware Settings")
