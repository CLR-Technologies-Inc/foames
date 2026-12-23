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

"""The Odoo adapter registered through the `foames_erp_adapters` hook.

Odoo is an ERP whose External JSON-2 API (Odoo 19+) exposes every model's methods over
`/json/2/{model}/{method}` with a bearer API key. An External Reference's `external_id`
is the value of the mapped model's lookup field — `default_code` for an Item, `name` for
a work center, production order or work order — found through `search_read`.

The adapter only reads. Odoo's API also accepts `create`, `write` and `unlink`, but those
are a separate, gated decision — see docs/vendors/odoo/README.md.
"""

from __future__ import annotations

from foames.foames_adapters.base import AdapterError, AdapterUnavailable, ERPAdapter, ResolvedReference
from foames.foames_adapters.odoo import ADAPTER_KEY, entities
from foames.foames_adapters.odoo.rest import OdooError

LOOKUP_FIELDS = ("id", "display_name")


class OdooAdapter(ERPAdapter):
	key = ADAPTER_KEY
	label = "Odoo"

	def __init__(self, settings=None, transport=None):
		# Both are for tests; on a site the settings are read from Odoo Settings.
		self._settings = settings
		self._transport = transport

	@property
	def settings(self):
		if self._settings is not None:
			return self._settings
		from foames.foames_adapters.doctype.odoo_settings.odoo_settings import get_settings

		return get_settings()

	@property
	def reference_map(self) -> dict[str, str]:
		return {reference_type: spec.model for reference_type, spec in self.settings.model_specs().items()}

	def is_available(self) -> bool:
		settings = self.settings
		return bool(settings.enabled and (settings.instance_url or "").strip())

	def fetch(self, erp_type: str, reference_type: str, external_id: str) -> ResolvedReference | None:
		spec = self.settings.model_specs()[reference_type]
		client = self.settings.client(self._transport)
		fields = list(dict.fromkeys([*LOOKUP_FIELDS, spec.lookup_field, *spec.label_fields]))
		try:
			rows = client.search_read(
				spec.model,
				domain=spec.lookup_domain(external_id),
				fields=fields,
				limit=2,
			)
		except OdooError as e:
			raise self.adapter_error(e)
		if not rows:
			return None
		if len(rows) > 1:
			raise AdapterError(
				f"{self.label}: '{external_id}' matches more than one {spec.model} record; "
				"the lookup field is not unique"
			)
		record = rows[0]
		return ResolvedReference(
			reference_type=reference_type,
			external_id=str(record.get("id") if spec.lookup_field == "id" else external_id),
			label=entities.record_label(record, spec, fallback=external_id),
			data={"record": record, "model": spec.model},
		)

	def adapter_error(self, error: OdooError) -> AdapterError:
		if error.transient:
			return AdapterUnavailable(f"{self.label}: {error}")
		return AdapterError(f"{self.label}: {error}")
