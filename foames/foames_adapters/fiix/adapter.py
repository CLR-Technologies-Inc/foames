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

"""The Fiix adapter registered through the `foames_erp_adapters` hook.

Fiix is Rockwell Automation's cloud CMMS. Its API answers `FindByIdRequest`/`FindRequest` calls
for object classes such as `Asset`, `WorkOrder` and `User`. An External Reference's `external_id`
is the object's numeric `id`, or a `strCode`/`strName` looked up exactly; the mapping row's class
name decides which Fiix object class the reference type resolves against. The adapter only
reads — nothing here needs the write gate.
"""

from __future__ import annotations

from foames.foames_adapters.base import AdapterError, AdapterUnavailable, ERPAdapter, ResolvedReference
from foames.foames_adapters.fiix import ADAPTER_KEY, entities
from foames.foames_adapters.fiix.client import FiixError

LOOKUP_FIELDS = "id, strName, strCode, strDescription"


class FiixAdapter(ERPAdapter):
	key = ADAPTER_KEY
	label = "Fiix"

	def __init__(self, settings=None, transport=None):
		# Both are for tests; on a site the settings are read from Fiix Settings.
		self._settings = settings
		self._transport = transport

	@property
	def settings(self):
		if self._settings is not None:
			return self._settings
		from foames.foames_adapters.doctype.fiix_settings.fiix_settings import get_settings

		return get_settings()

	@property
	def reference_map(self) -> dict[str, str]:
		return {
			reference_type: spec.class_name for reference_type, spec in self.settings.entity_specs().items()
		}

	def is_available(self) -> bool:
		settings = self.settings
		return bool(settings.enabled and settings.base_url)

	def fetch(self, erp_type: str, reference_type: str, external_id: str) -> ResolvedReference | None:
		spec = self.settings.entity_specs()[reference_type]
		client = self.settings.client(self._transport)
		try:
			record = self.lookup(client, spec.class_name, external_id)
		except FiixError as e:
			raise self.adapter_error(e)
		except ValueError:
			# An id that cannot name a Fiix record cannot exist.
			return None
		if record is None:
			return None
		return ResolvedReference(
			reference_type=reference_type,
			external_id=entities.record_id(record) or external_id,
			label=entities.record_label(record, spec.label_field, fallback=external_id),
			data={"class_name": spec.class_name},
		)

	@staticmethod
	def lookup(client, class_name: str, external_id: str):
		"""One Fiix object: `FindByIdRequest` for a numeric id; otherwise an exact `strCode`
		match, then an exact `strName` match. More than one match is a configuration error, not
		a guess."""
		external_id = (external_id or "").strip()
		if not external_id:
			return None
		if external_id.isdigit():
			return client.find_by_id(class_name, external_id, fields=LOOKUP_FIELDS)
		for field in ("strCode", "strName"):
			rows = client.find(
				class_name,
				fields=LOOKUP_FIELDS,
				filters=[{"ql": f"{field} = ?", "parameters": [external_id]}],
				max_objects=2,
			)
			if len(rows) > 1:
				raise AdapterError(f"Fiix {class_name}: {external_id!r} matches more than one {field}")
			if rows:
				return rows[0]
		return None

	def adapter_error(self, error: FiixError) -> AdapterError:
		if error.transient:
			return AdapterUnavailable(f"{self.label}: {error}")
		return AdapterError(f"{self.label}: {error}")
