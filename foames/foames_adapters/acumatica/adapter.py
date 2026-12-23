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

"""The Acumatica adapter registered through the `foames_erp_adapters` hook.

Acumatica is an ERP with a manufacturing module. Its contract-based REST API exposes each
contract endpoint's entities under `/entity/{Endpoint}/{Version}/{Entity}`; an External
Reference's `external_id` is the entity's key value(s), `|`-separated — a Job Card is
`ORDER|OPERATION_NBR` resolved against the production order's `Operations` expansion. The
mapping rows in Acumatica Settings say which contract entity each kernel reference type
resolves to; the defaults cover Item, Location, Workstation, Work Order and Job Card.

The adapter only reads. Acumatica's contract also accepts writes and actions (for example
releasing a production order), but those are a separate, gated decision — see
docs/vendors/acumatica/README.md.
"""

from __future__ import annotations

from foames.foames_adapters.acumatica import ADAPTER_KEY
from foames.foames_adapters.acumatica import entities
from foames.foames_adapters.acumatica.rest import AcumaticaError
from foames.foames_adapters.base import AdapterError, AdapterUnavailable, ERPAdapter, ResolvedReference


class AcumaticaAdapter(ERPAdapter):
	key = ADAPTER_KEY
	label = "Acumatica"

	def __init__(self, settings=None, transport=None):
		# Both are for tests; on a site the settings are read from Acumatica Settings.
		self._settings = settings
		self._transport = transport

	@property
	def settings(self):
		if self._settings is not None:
			return self._settings
		from foames.foames_adapters.doctype.acumatica_settings.acumatica_settings import get_settings

		return get_settings()

	@property
	def reference_map(self) -> dict[str, str]:
		return {
			reference_type: f"{spec.endpoint or 'default'}/{spec.entity}"
			for reference_type, spec in self.settings.entity_specs().items()
		}

	def is_available(self) -> bool:
		settings = self.settings
		return bool(settings.enabled and (settings.instance_url or "").strip())

	def fetch(self, erp_type: str, reference_type: str, external_id: str) -> ResolvedReference | None:
		spec = self.settings.entity_specs()[reference_type]
		if not spec.entity:
			raise AdapterError(f"{self.label}: {reference_type} has no Acumatica entity mapped")
		try:
			key_values, child_value = entities.parse_external_id(spec, external_id)
		except ValueError as e:
			raise AdapterError(f"{self.label}: {e}")
		client = self.settings.client(self._transport)
		keys = dict(zip(spec.key_fields, key_values))
		expand = spec.expand or spec.child_expand or None
		try:
			rows = client.entity_by_keys(
				spec.entity,
				keys,
				endpoint=spec.endpoint or None,
				version=spec.version or None,
				expand=expand,
				extra_filter=spec.extra_filter or None,
			)
		except AcumaticaError as e:
			raise self.adapter_error(e)
		if not rows:
			return None
		record = rows[0]
		child = None
		if spec.child_key:
			child = entities.pick_child(record, spec, child_value)
			if child is None:
				return None
		canonical = entities.KEY_SEPARATOR.join(
			list(key_values) + ([child_value] if child_value else [])
		)
		label = entities.record_label(record, spec, fallback=external_id)
		if child is not None:
			label = f"{label} / {child_value}"
		return ResolvedReference(
			reference_type=reference_type,
			external_id=canonical,
			label=label,
			data={"record": record, "child": child} if child is not None else {"record": record},
		)

	def adapter_error(self, error: AcumaticaError) -> AdapterError:
		if error.transient:
			return AdapterUnavailable(f"{self.label}: {error}")
		return AdapterError(f"{self.label}: {error}")
