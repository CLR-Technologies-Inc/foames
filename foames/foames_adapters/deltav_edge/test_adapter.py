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

"""The DeltaV Edge adapter against the scripted fake: which request each reference type sends
and how every answer maps onto the adapter contract. No Frappe site needed."""

import unittest
from types import SimpleNamespace

from foames.foames_adapters.base import (
	AdapterError,
	AdapterUnavailable,
	ResolvedReference,
	UnsupportedReferenceType,
)
from foames.foames_adapters.deltav_edge import ADAPTER_KEY
from foames.foames_adapters.deltav_edge.adapter import DeltaVEdgeAdapter
from foames.foames_adapters.deltav_edge.entities import DEFAULT_ENTITIES, spec_from_override
from foames.foames_adapters.deltav_edge.fake import FakeEdge, entity, ok
from foames.foames_adapters.deltav_edge.rest import Connection, Response, RestClient

ASSET = entity(entity_id="9001", kind="Equipment Module", name="Reactor R-101")
MODULE = entity(entity_id="42", kind="Control Module", name="PID-101")


class Settings(SimpleNamespace):
	"""Stands in for DeltaV Edge Settings: the methods the adapter uses."""

	overrides = {}  # noqa: RUF012

	def entity_specs(self):
		specs = dict(DEFAULT_ENTITIES)
		for reference_type, row in self.overrides.items():
			specs[reference_type] = spec_from_override(row)
		return specs

	def client(self, transport=None):
		return RestClient(
			Connection(
				edge_url=self.edge_url,
				auth_method="Profile",
				username="op",
				password="s3cret",
			),
			transport=transport,
		)


def adapter(
	fake=None, enabled=1, edge_url="https://edge.example.com", overrides=None, system_name="PH-MS-EDGE-PP_S"
):
	settings = Settings(enabled=enabled, edge_url=edge_url, system_name=system_name)
	settings.overrides = overrides or {}
	return DeltaVEdgeAdapter(settings, transport=fake or FakeEdge())


def gets(fake, fragment):
	return [r for r in fake.requests if r["method"] == "GET" and fragment in r["path"]]


class TestContract(unittest.TestCase):
	def test_key_and_label(self):
		self.assertEqual(DeltaVEdgeAdapter.key, ADAPTER_KEY)
		self.assertEqual(DeltaVEdgeAdapter.label, "Emerson DeltaV Edge")

	def test_unavailable_without_settings(self):
		self.assertFalse(adapter(enabled=0).is_available())
		self.assertFalse(adapter(edge_url="").is_available())
		self.assertTrue(adapter().is_available())

	def test_unsupported_reference_type(self):
		with self.assertRaises(UnsupportedReferenceType):
			adapter().resolve("Item", "123")

	def test_reference_map_covers_defaults(self):
		mapped = adapter().reference_map
		for reference_type in DEFAULT_ENTITIES:
			self.assertEqual(mapped[reference_type], "graph")


class TestResolve(unittest.TestCase):
	def test_asset_by_entity_id(self):
		fake = FakeEdge().on("GET", "/graph/9001", ok(ASSET))
		result = adapter(fake).resolve("Asset", "9001")
		self.assertIsInstance(result, ResolvedReference)
		self.assertEqual(result.label, "Reactor R-101")
		self.assertEqual(result.external_id, "9001")
		self.assertEqual(result.data["kind"], "Equipment Module")

	def test_asset_by_path_prepends_system_name(self):
		fake = FakeEdge().on("GET", "/graph", ok(ASSET))
		result = adapter(fake).resolve("Asset", "AREA_A/REACTOR_R101")
		self.assertEqual(result.label, "Reactor R-101")
		get = gets(fake, "/graph")[0]
		self.assertEqual(get["query"]["path"], "PH-MS-EDGE-PP_S/AREA_A/REACTOR_R101")

	def test_path_already_qualified_is_not_doubled(self):
		fake = FakeEdge().on("GET", "/graph", ok(ASSET))
		adapter(fake).resolve("Asset", "PH-MS-EDGE-PP_S/AREA_A/REACTOR_R101")
		self.assertEqual(gets(fake, "/graph")[0]["query"]["path"], "PH-MS-EDGE-PP_S/AREA_A/REACTOR_R101")

	def test_workstation_is_a_control_module(self):
		fake = FakeEdge().on("GET", "/graph/42", ok(MODULE))
		result = adapter(fake).resolve("Workstation", "42")
		self.assertEqual(result.label, "PID-101")

	def test_wrong_kind_does_not_resolve(self):
		# An Asset mapping must not accept a Control Module.
		fake = FakeEdge().on("GET", "/graph/42", ok(MODULE))
		self.assertIsNone(adapter(fake).resolve("Asset", "42"))

	def test_site_override_accepts_any_kind(self):
		fake = FakeEdge().on("GET", "/graph/42", ok(MODULE))
		result = adapter(fake, overrides={"Item": {"entity_kinds": ""}}).resolve("Item", "42")
		self.assertEqual(result.label, "PID-101")

	def test_site_override_restricts_kinds(self):
		fake = FakeEdge().on("GET", "/graph/9001", ok(ASSET))
		overrides = {"Asset": {"entity_kinds": "Control Module"}}
		self.assertIsNone(adapter(fake, overrides=overrides).resolve("Asset", "9001"))

	def test_missing_entity_resolves_none(self):
		self.assertIsNone(adapter(FakeEdge()).resolve("Asset", "404404"))

	def test_empty_id_resolves_none(self):
		self.assertIsNone(adapter(FakeEdge()).resolve("Asset", "  "))

	def test_transient_error_is_unavailable(self):
		fake = FakeEdge().on("GET", "/graph/", Response(503, {}, b""))
		with self.assertRaises(AdapterUnavailable):
			adapter(fake).resolve("Asset", "9001")

	def test_client_error_is_adapter_error(self):
		fake = FakeEdge().on("GET", "/graph/", Response(400, {}, b"bad"))
		with self.assertRaises(AdapterError) as ctx:
			adapter(fake).resolve("Asset", "9001")
		self.assertNotIsInstance(ctx.exception, AdapterUnavailable)


if __name__ == "__main__":
	unittest.main()
