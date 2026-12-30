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

"""The IBM Maximo adapter registered through the `foames_erp_adapters` hook.

Maximo Manage is IBM's enterprise asset-management system. Its REST/JSON (OSLC) API answers
`oslc.where`-filtered collections of object structures such as `mxapiasset` and `mxapiitem`.
An External Reference's `external_id` is matched against the mapping row's key fields — for
example `assetnum` — and must match exactly one record. The adapter only reads — nothing
here needs the write gate.
"""

from __future__ import annotations

from foames.foames_adapters.base import AdapterError, AdapterUnavailable, ERPAdapter, ResolvedReference
from foames.foames_adapters.maximo import ADAPTER_KEY, entities
from foames.foames_adapters.maximo.client import MaximoError


class MaximoAdapter(ERPAdapter):
	key = ADAPTER_KEY
	label = "IBM Maximo"

	def __init__(self, settings=None, transport=None):
		# Both are for tests; on a site the settings are read from Maximo Settings.
		self._settings = settings
		self._transport = transport

	@property
	def settings(self):
		if self._settings is not None:
			return self._settings
		from foames.foames_adapters.doctype.maximo_settings.maximo_settings import get_settings

		return get_settings()

	@property
	def reference_map(self) -> dict[str, str]:
		return {reference_type: spec.os_name for reference_type, spec in self.settings.entity_specs().items()}

	def is_available(self) -> bool:
		settings = self.settings
		return bool(settings.enabled and settings.base_url)

	def fetch(self, erp_type: str, reference_type: str, external_id: str) -> ResolvedReference | None:
		spec = self.settings.entity_specs()[reference_type]
		client = self.settings.client(self._transport)
		try:
			record = self.lookup(client, spec, external_id)
		except MaximoError as e:
			raise self.adapter_error(e)
		if record is None:
			return None
		return ResolvedReference(
			reference_type=reference_type,
			external_id=entities.record_id(record) or external_id,
			label=entities.record_label(record, spec.label_fields, fallback=external_id),
			data={"os_name": spec.os_name},
		)

	@staticmethod
	def lookup(client, spec, external_id: str):
		"""One Maximo record: an `oslc.where` equality on each of the spec's key fields in
		turn. More than one match is a configuration error, not a guess. A spec without key
		fields cannot resolve by value and answers None."""
		external_id = (external_id or "").strip()
		if not external_id or not spec.key_fields:
			return None
		if '"' in external_id:
			# oslc.where quotes character values with double quotes and has no escape for one
			# inside the value, so such a value cannot be matched exactly.
			raise AdapterError(f"Maximo {spec.os_name}: {external_id!r} contains a double quote")
		for field_name in spec.key_fields:
			# Maximo's oslc.where syntax: a character value in double quotes, no spaces
			# around the operator.
			where = f'{field_name}="{external_id}"'
			# No oslc.select: attribute names differ per object structure and a wrong one fails
			# the whole query; the full record comes back through the member href.
			members, _ = client.find(spec.os_name, where=where, page_size=2)
			if len(members) > 1:
				raise AdapterError(
					f"Maximo {spec.os_name}: {external_id!r} matches more than one {field_name}"
				)
			if members:
				return _record_from_member(client, members[0])
		return None

	def adapter_error(self, error: MaximoError) -> AdapterError:
		if error.transient:
			return AdapterUnavailable(f"{self.label}: {error}")
		return AdapterError(f"{self.label}: {error}")


def _record_from_member(client, member) -> dict | None:
	"""The member's attributes: inline fields when present, otherwise the href is fetched."""
	if not isinstance(member, dict):
		return None
	attributes = {k: v for k, v in member.items() if k != "href"}
	if attributes:
		return attributes
	href = member.get("href")
	if not href:
		return None
	return client.follow_href(href)
