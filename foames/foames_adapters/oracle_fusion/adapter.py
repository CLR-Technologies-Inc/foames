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

"""The Oracle Fusion adapter registered through the `foames_erp_adapters` hook.

Oracle Fusion Cloud SCM is an ERP with a manufacturing module. Its REST resources are
addressed as `/fscmRestApi/resources/{version}/{resource}`; an External Reference's
`external_id` is the resource's key value(s), `|`-separated — a Job Card is
`ORGANIZATION_CODE|WORK_ORDER_NUMBER|OPERATION_SEQUENCE_NUMBER`, resolved through the
parent work order's child collection. The
mapping rows in Oracle Fusion Settings say which resource each kernel reference type
resolves to; the defaults cover Item, Work Order and Job Card.

The adapter only reads. Fusion's REST API also accepts writes, but those are a
separate, gated decision — see docs/vendors/oracle_fusion/README.md.
"""

from __future__ import annotations

from foames.foames_adapters.base import AdapterError, AdapterUnavailable, ERPAdapter, ResolvedReference
from foames.foames_adapters.oracle_fusion import ADAPTER_KEY, entities
from foames.foames_adapters.oracle_fusion.rest import FusionError


AUTH_STATUSES = {401, 403}


class OracleFusionAdapter(ERPAdapter):
	key = ADAPTER_KEY
	label = "Oracle Fusion"

	def __init__(self, settings=None, transport=None):
		# Both are for tests; on a site the settings are read from Oracle Fusion Settings.
		self._settings = settings
		self._transport = transport

	@property
	def settings(self):
		if self._settings is not None:
			return self._settings
		from foames.foames_adapters.doctype.oracle_fusion_settings.oracle_fusion_settings import get_settings

		return get_settings()

	@property
	def reference_map(self) -> dict[str, str]:
		return {reference_type: spec.entity for reference_type, spec in self.settings.entity_specs().items()}

	def is_available(self) -> bool:
		settings = self.settings
		return bool(settings.enabled and (settings.instance_url or "").strip())

	def fetch(self, erp_type: str, reference_type: str, external_id: str) -> ResolvedReference | None:
		spec = self.settings.entity_specs()[reference_type]
		if not spec.entity:
			raise AdapterError(f"{self.label}: {reference_type} has no Fusion resource mapped")
		try:
			key_values = entities.parse_external_id(spec, external_id)
		except ValueError as e:
			raise AdapterError(f"{self.label}: {e}")
		client = self.settings.client(self._transport)
		# No `fields` list: field spellings differ between pods and releases, and an
		# unknown name fails the whole query. The full row lets record_label pick
		# tolerantly; the `q` finder already restricts to the spec's key fields.
		parent_count = len(spec.parent_key_fields)
		parent_values, own_values = key_values[:parent_count], key_values[parent_count:]
		try:
			if spec.parent_entity:
				# A child record: find the parent first — its resource id goes into
				# the child path, e.g. workOrders/{WorkOrderId}/child/WorkOrderOperation.
				parents = client.matches(spec.parent_entity, query=spec.parent_query_for(parent_values))
				if len(parents) > 1:
					raise AdapterError(
						f"{self.label}: '{external_id}' matches more than one {spec.parent_entity} "
						"record; the parent key fields are not unique"
					)
				if not parents:
					return None
				parent_id = parents[0].get(spec.parent_id_field)
				if parent_id in (None, ""):
					raise AdapterError(
						f"{self.label}: the {spec.parent_entity} record carries no {spec.parent_id_field}"
					)
				resource = spec.child_path(parent_id)
			else:
				resource = spec.entity
			rows = client.matches(resource, query=spec.query_for(own_values))
		except FusionError as e:
			raise self.adapter_error(e)
		if not rows:
			return None
		if len(rows) > 1:
			raise AdapterError(
				f"{self.label}: '{external_id}' matches more than one {spec.entity} record; "
				"the key fields are not unique"
			)
		record = rows[0]
		canonical = entities.KEY_SEPARATOR.join(key_values)
		return ResolvedReference(
			reference_type=reference_type,
			external_id=canonical,
			label=entities.record_label(record, spec, fallback=external_id),
			data={"record": record, "resource": spec.entity},
		)

	def adapter_error(self, error: FusionError) -> AdapterError:
		# A rejected or expired credential leaves the reference Unverified and lets the save
		# go on, the same as an outage; a bad finder or resource path stays a hard error.
		if error.transient or error.status in AUTH_STATUSES:
			return AdapterUnavailable(f"{self.label}: {error}")
		return AdapterError(f"{self.label}: {error}")
