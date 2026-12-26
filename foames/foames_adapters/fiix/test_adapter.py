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

"""The Fiix adapter against the scripted fake: which request each reference type sends and how
every answer maps onto the adapter contract. No Frappe site needed."""

import unittest
from types import SimpleNamespace

from foames.foames_adapters.base import (
	AdapterError,
	AdapterUnavailable,
	ResolvedReference,
	UnsupportedReferenceType,
)
from foames.foames_adapters.fiix import ADAPTER_KEY
from foames.foames_adapters.fiix.adapter import FiixAdapter
from foames.foames_adapters.fiix.client import Connection, FiixClient, Response
from foames.foames_adapters.fiix.entities import DEFAULT_ENTITIES, spec_from_override
from foames.foames_adapters.fiix.fake import FakeFiix, asset, find_by_id_response, find_response, ok

ASSET = asset(object_id=9001, name="Reactor R-101")


class Settings(SimpleNamespace):
	"""Stands in for Fiix Settings: the methods the adapter uses."""

	overrides = {}  # noqa: RUF012

	def entity_specs(self):
		specs = dict(DEFAULT_ENTITIES)
		for reference_type, row in self.overrides.items():
			specs[reference_type] = spec_from_override(row)
		return specs

	def client(self, transport=None):
		return FiixClient(
			Connection(
				base_url=self.base_url,
				app_key="macmmsackp-app",
				access_key="macmmsaakp-access",
				secret_key="s3cret",
			),
			transport=transport,
		)


def adapter(fake=None, enabled=1, base_url="https://acme.macmms.com", overrides=None):
	settings = Settings(enabled=enabled, base_url=base_url)
	settings.overrides = overrides or {}
	return FiixAdapter(settings, transport=fake or FakeFiix())


def posts(fake):
	return [r for r in fake.requests if r["method"] == "POST"]


class TestContract(unittest.TestCase):
	def test_key_and_label(self):
		self.assertEqual(FiixAdapter.key, ADAPTER_KEY)
		self.assertEqual(FiixAdapter.label, "Fiix")

	def test_unavailable_without_settings(self):
		self.assertFalse(adapter(enabled=0).is_available())
		self.assertFalse(adapter(base_url="").is_available())
		self.assertTrue(adapter().is_available())

	def test_unsupported_reference_type(self):
		with self.assertRaises(UnsupportedReferenceType):
			adapter().resolve("Item", "123")

	def test_reference_map_covers_defaults(self):
		mapped = adapter().reference_map
		for reference_type, spec in DEFAULT_ENTITIES.items():
			self.assertEqual(mapped[reference_type], spec.class_name)


class TestResolve(unittest.TestCase):
	def test_asset_by_id(self):
		fake = FakeFiix().on("FindByIdRequest", ok(find_by_id_response(ASSET)))
		result = adapter(fake).resolve("Asset", "9001")
		self.assertIsInstance(result, ResolvedReference)
		self.assertEqual(result.label, "Reactor R-101")
		self.assertEqual(result.external_id, "9001")
		self.assertEqual(result.data["class_name"], "Asset")
		self.assertEqual(posts(fake)[0]["query"]["action"], "FindByIdRequest")

	def test_location_resolves_against_asset(self):
		fake = FakeFiix().on("FindByIdRequest", ok(find_by_id_response(ASSET)))
		result = adapter(fake).resolve("Location", "9001")
		self.assertEqual(result.label, "Reactor R-101")
		self.assertEqual(posts(fake)[0]["body"]["className"], "Asset")

	def test_code_lookup_uses_find_with_strcode(self):
		fake = FakeFiix().on("FindRequest", ok(find_response([ASSET])))
		result = adapter(fake).resolve("Asset", "A-9001")
		self.assertEqual(result.label, "Reactor R-101")
		body = posts(fake)[0]["body"]
		self.assertEqual(body["_maCn"], "FindRequest")
		self.assertEqual(body["filters"][0]["ql"], "strCode = ?")
		self.assertEqual(body["filters"][0]["parameters"], ["A-9001"])

	def test_name_lookup_when_code_misses(self):
		calls = []

		def answer(request):
			calls.append(request["body"]["filters"][0]["ql"])
			if request["body"]["filters"][0]["ql"] == "strCode = ?":
				return ok(find_response([]))
			return ok(find_response([ASSET]))

		result = adapter(FakeFiix().on("FindRequest", answer)).resolve("Asset", "Reactor R-101")
		self.assertEqual(result.label, "Reactor R-101")
		self.assertEqual(calls, ["strCode = ?", "strName = ?"])

	def test_ambiguous_code_is_an_error_not_a_guess(self):
		fake = FakeFiix().on("FindRequest", ok(find_response([ASSET, dict(ASSET, id=9002)])))
		with self.assertRaises(AdapterError):
			adapter(fake).resolve("Asset", "A-9001")

	def test_missing_record_resolves_none(self):
		self.assertIsNone(adapter(FakeFiix()).resolve("Asset", "404404"))

	def test_empty_id_resolves_none(self):
		self.assertIsNone(adapter(FakeFiix()).resolve("Asset", "  "))

	def test_site_override_maps_another_class(self):
		fake = FakeFiix().on("FindByIdRequest", ok(find_by_id_response({"id": 5, "strName": "Pump-1"})))
		overrides = {"Item": {"class_name": "Product", "label_field": "strName"}}
		result = adapter(fake, overrides=overrides).resolve("Item", "5")
		self.assertEqual(result.label, "Pump-1")
		self.assertEqual(posts(fake)[0]["body"]["className"], "Product")

	def test_transient_error_is_unavailable(self):
		fake = FakeFiix().on("FindByIdRequest", Response(503, {}, b""))
		with self.assertRaises(AdapterUnavailable):
			adapter(fake).resolve("Asset", "9001")

	def test_fiix_error_object_is_adapter_error(self):
		fake = FakeFiix().on(
			"FindByIdRequest",
			ok(
				{
					"_maCn": "FindByIdResponse",
					"error": {"leg": "SERVER_REQUEST_PROCESS", "code": 1, "message": "denied"},
				}
			),
		)
		with self.assertRaises(AdapterError) as ctx:
			adapter(fake).resolve("Asset", "9001")
		self.assertNotIsInstance(ctx.exception, AdapterUnavailable)


if __name__ == "__main__":
	unittest.main()
