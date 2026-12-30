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

"""The Maximo adapter against the scripted fake: which request each reference type sends and
how every answer maps onto the adapter contract. No Frappe site needed."""

import unittest
from types import SimpleNamespace

from foames.foames_adapters.base import (
	AdapterError,
	AdapterUnavailable,
	ResolvedReference,
	UnsupportedReferenceType,
)
from foames.foames_adapters.maximo import ADAPTER_KEY
from foames.foames_adapters.maximo.adapter import MaximoAdapter
from foames.foames_adapters.maximo.client import Connection, MaximoClient, Response
from foames.foames_adapters.maximo.entities import DEFAULT_ENTITIES, spec_from_override
from foames.foames_adapters.maximo.fake import FakeMaximo, asset, collection, ok

ASSET = asset(assetnum="PUMP-101")


class Settings(SimpleNamespace):
	"""Stands in for Maximo Settings: the methods the adapter uses."""

	overrides = {}  # noqa: RUF012

	def entity_specs(self):
		specs = dict(DEFAULT_ENTITIES)
		for reference_type, row in self.overrides.items():
			specs[reference_type] = spec_from_override(row)
		return specs

	def client(self, transport=None):
		return MaximoClient(
			Connection(
				base_url=self.base_url,
				api_key="mxkey-123",
			),
			transport=transport,
		)


def adapter(fake=None, enabled=1, base_url="https://maximo.example.com/maximo", overrides=None):
	settings = Settings(enabled=enabled, base_url=base_url)
	settings.overrides = overrides or {}
	return MaximoAdapter(settings, transport=fake or FakeMaximo())


def gets(fake):
	return [r for r in fake.requests if r["method"] == "GET"]


class TestContract(unittest.TestCase):
	def test_key_and_label(self):
		self.assertEqual(MaximoAdapter.key, ADAPTER_KEY)
		self.assertEqual(MaximoAdapter.label, "IBM Maximo")

	def test_unavailable_without_settings(self):
		self.assertFalse(adapter(enabled=0).is_available())
		self.assertFalse(adapter(base_url="").is_available())
		self.assertTrue(adapter().is_available())

	def test_unsupported_reference_type(self):
		with self.assertRaises(UnsupportedReferenceType):
			adapter().resolve("Work Order", "WO-1")

	def test_reference_map_covers_defaults(self):
		mapped = adapter().reference_map
		for reference_type, spec in DEFAULT_ENTITIES.items():
			self.assertEqual(mapped[reference_type], spec.os_name)


class TestResolve(unittest.TestCase):
	def test_asset_by_key_field(self):
		fake = FakeMaximo().on("mxapiasset", ok(collection([ASSET])))
		result = adapter(fake).resolve("Asset", "PUMP-101")
		self.assertIsInstance(result, ResolvedReference)
		self.assertEqual(result.label, "Centrifugal pump")
		self.assertEqual(result.external_id, "PUMP-101")
		self.assertEqual(result.data["os_name"], "mxapiasset")
		self.assertIn('assetnum="PUMP-101"', gets(fake)[0]["query"]["oslc.where"])

	def test_item_resolves_against_mxapiitem(self):
		fake = FakeMaximo().on(
			"mxapiitem",
			ok(collection([{"itemnum": "BRG-6205", "description": "Ball bearing"}])),
		)
		result = adapter(fake).resolve("Item", "BRG-6205")
		self.assertEqual(result.label, "Ball bearing")
		self.assertIn('itemnum="BRG-6205"', gets(fake)[0]["query"]["oslc.where"])

	def test_second_key_field_is_tried_when_first_misses(self):
		calls = []

		def answer(request):
			where = request["query"]["oslc.where"]
			calls.append(where)
			if "assetnum" in where:
				return ok(collection([]))
			return ok(collection([ASSET]))

		overrides = {"Asset": {"object_structure": "mxapiasset", "key_fields": "assetnum,description"}}
		result = adapter(FakeMaximo().on("mxapiasset", answer), overrides=overrides).resolve(
			"Asset", "Centrifugal pump"
		)
		self.assertEqual(result.label, "Centrifugal pump")
		self.assertEqual(len(calls), 2)
		self.assertIn('description="Centrifugal pump"', calls[1])

	def test_ambiguous_match_is_an_error_not_a_guess(self):
		fake = FakeMaximo().on("mxapiasset", ok(collection([ASSET, asset(assetnum="PUMP-102")])))
		with self.assertRaises(AdapterError):
			adapter(fake).resolve("Asset", "PUMP-101")

	def test_missing_record_resolves_none(self):
		self.assertIsNone(adapter(FakeMaximo()).resolve("Asset", "NOPE-1"))

	def test_empty_id_resolves_none(self):
		self.assertIsNone(adapter(FakeMaximo()).resolve("Asset", "  "))

	def test_spec_without_key_fields_resolves_none(self):
		overrides = {"Asset": {"object_structure": "mxapiasset", "key_fields": ""}}
		self.assertIsNone(adapter(FakeMaximo(), overrides=overrides).resolve("Asset", "PUMP-101"))

	def test_site_override_maps_another_structure(self):
		fake = FakeMaximo().on(
			"mxapiwodetail",
			ok(collection([{"wonum": "WO-42", "description": "Overhaul pump"}])),
		)
		overrides = {
			"Work Order": {
				"object_structure": "mxapiwodetail",
				"key_fields": "wonum",
				"label_fields": "description",
			}
		}
		result = adapter(fake, overrides=overrides).resolve("Work Order", "WO-42")
		self.assertEqual(result.label, "Overhaul pump")
		self.assertEqual(result.data["os_name"], "mxapiwodetail")

	def test_single_quotes_pass_through_inside_double_quotes(self):
		fake = FakeMaximo().on("mxapiasset", ok(collection([])))
		adapter(fake).resolve("Asset", "O'BRIEN-1")
		where = gets(fake)[0]["query"]["oslc.where"]
		self.assertEqual(where, 'assetnum="O\'BRIEN-1"')

	def test_a_double_quote_in_the_id_is_refused_without_a_request(self):
		fake = FakeMaximo()
		with self.assertRaises(AdapterError):
			adapter(fake).resolve("Asset", 'PUMP"101')
		self.assertEqual(gets(fake), [])

	def test_transient_error_is_unavailable(self):
		fake = FakeMaximo().on("mxapiasset", Response(503, {}, b""))
		with self.assertRaises(AdapterUnavailable):
			adapter(fake).resolve("Asset", "PUMP-101")

	def test_maximo_error_is_adapter_error(self):
		fake = FakeMaximo().on("mxapiasset", Response(400, {}, b'{"message": "denied"}'))
		with self.assertRaises(AdapterError) as ctx:
			adapter(fake).resolve("Asset", "PUMP-101")
		self.assertNotIsInstance(ctx.exception, AdapterUnavailable)


if __name__ == "__main__":
	unittest.main()
