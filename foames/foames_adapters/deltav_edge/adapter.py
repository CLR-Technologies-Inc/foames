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

"""The DeltaV Edge adapter registered through the `foames_erp_adapters` hook.

DeltaV Edge is Emerson's read-only edge replica of a DeltaV system: its REST API serves the
control hierarchy (the `graph` endpoint), cached parameter history, and cached alarms,
events and batch events. Every kernel reference type a site maps resolves to one graph
entity, addressed by numeric entity id or by `{system}/{path}`; the mapping row's entity
kinds decide which graph objects count. The adapter only reads — the Edge offers no write
API, and nothing here needs the write gate.
"""

from __future__ import annotations

from foames.foames_adapters.base import AdapterError, AdapterUnavailable, ERPAdapter, ResolvedReference
from foames.foames_adapters.deltav_edge import ADAPTER_KEY
from foames.foames_adapters.deltav_edge import entities
from foames.foames_adapters.deltav_edge.rest import EdgeError

GRAPH = "graph"


class DeltaVEdgeAdapter(ERPAdapter):
	key = ADAPTER_KEY
	label = "Emerson DeltaV Edge"

	def __init__(self, settings=None, transport=None):
		# Both are for tests; on a site the settings are read from DeltaV Edge Settings.
		self._settings = settings
		self._transport = transport

	@property
	def settings(self):
		if self._settings is not None:
			return self._settings
		from foames.foames_adapters.doctype.deltav_edge_settings.deltav_edge_settings import get_settings

		return get_settings()

	@property
	def reference_map(self) -> dict[str, str]:
		return {reference_type: GRAPH for reference_type in self.settings.entity_specs()}

	def is_available(self) -> bool:
		settings = self.settings
		return bool(settings.enabled and settings.edge_url)

	def fetch(self, erp_type: str, reference_type: str, external_id: str) -> ResolvedReference | None:
		specs = self.settings.entity_specs()
		spec = specs[reference_type]
		client = self.settings.client(self._transport)
		try:
			record = entities.entity_record(self.lookup(client, external_id))
		except EdgeError as e:
			raise self.adapter_error(e)
		if record is None:
			return None
		kind = entities.entity_kind(record)
		if not spec.accepts(kind):
			return None
		canonical = entities.entity_id(record) or external_id
		return ResolvedReference(
			reference_type=reference_type,
			external_id=canonical,
			label=entities.entity_label(record, spec.label_field, fallback=external_id),
			data={
				"entity_id": entities.entity_id(record),
				"path": entities.entity_path(record),
				"kind": kind,
			},
		)

	def lookup(self, client, external_id: str):
		"""One graph entity: `graph/{id}` for a numeric id, `graph?path=` otherwise. The system
		name from settings prefixes a path that does not already start with it."""
		external_id = (external_id or "").strip()
		if not external_id:
			return None
		if external_id.isdigit():
			return client.graph(entity_id=external_id)
		path = external_id
		system = (getattr(self.settings, "system_name", "") or "").strip()
		if system and not path.startswith(system + "/"):
			path = f"{system}/{path}"
		return client.graph(path=path)

	def adapter_error(self, error: EdgeError) -> AdapterError:
		if error.transient:
			return AdapterUnavailable(f"{self.label}: {error}")
		return AdapterError(f"{self.label}: {error}")
