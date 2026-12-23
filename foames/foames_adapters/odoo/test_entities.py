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

import unittest

from foames.foames_adapters.odoo.entities import (
	DEFAULT_MODELS,
	ModelSpec,
	label_value,
	record_label,
	spec_from_override,
)


class TestDefaults(unittest.TestCase):
	def test_defaults_cover_the_defensible_types(self):
		self.assertEqual(DEFAULT_MODELS["Item"].model, "product.product")
		self.assertEqual(DEFAULT_MODELS["Item"].lookup_field, "default_code")
		self.assertEqual(DEFAULT_MODELS["Location"].model, "stock.location")
		self.assertEqual(DEFAULT_MODELS["Location"].domain, (("usage", "=", "internal"),))
		self.assertEqual(DEFAULT_MODELS["Workstation"].model, "mrp.workcenter")
		self.assertEqual(DEFAULT_MODELS["Work Order"].model, "mrp.production")
		self.assertEqual(DEFAULT_MODELS["Job Card"].model, "mrp.workorder")

	def test_unmapped_types_are_absent(self):
		for reference_type in ("Bill of Materials", "Routing", "Batch", "Asset"):
			self.assertNotIn(reference_type, DEFAULT_MODELS)


class TestLookupDomain(unittest.TestCase):
	def test_lookup_field_equals_id(self):
		spec = DEFAULT_MODELS["Item"]
		self.assertEqual(spec.lookup_domain("AL-100"), [["default_code", "=", "AL-100"]])

	def test_id_lookup_compares_as_int(self):
		spec = ModelSpec(model="x.y", lookup_field="id")
		self.assertEqual(spec.lookup_domain("42"), [["id", "=", 42]])

	def test_extra_domain_is_appended(self):
		spec = DEFAULT_MODELS["Location"]
		domain = spec.lookup_domain("WH/Stock")
		self.assertEqual(domain[0], ["complete_name", "=", "WH/Stock"])
		self.assertEqual(domain[1], ["usage", "=", "internal"])


class TestOverrides(unittest.TestCase):
	def test_spec_from_override(self):
		spec = spec_from_override(
			{
				"model": "purchase.order",
				"lookup_field": "name",
				"label_fields": "partner_id, name",
				"domain": '[["state","=","purchase"]]',
			}
		)
		self.assertEqual(spec.model, "purchase.order")
		self.assertEqual(spec.lookup_field, "name")
		self.assertEqual(spec.label_fields, ("partner_id", "name"))
		self.assertEqual(spec.domain, (("state", "=", "purchase"),))

	def test_override_requires_model(self):
		with self.assertRaises(ValueError):
			spec_from_override({"model": "", "lookup_field": "id"})

	def test_bad_domain_json_rejected(self):
		with self.assertRaises(ValueError):
			spec_from_override({"model": "x.y", "domain": "not json"})
		with self.assertRaises(ValueError):
			spec_from_override({"model": "x.y", "domain": '{"a": 1}'})
		with self.assertRaises(ValueError):
			spec_from_override({"model": "x.y", "domain": '[["only-two"]]'})


class TestLabels(unittest.TestCase):
	def test_label_prefers_label_fields(self):
		spec = ModelSpec(model="x.y", label_fields=("name",))
		self.assertEqual(record_label({"name": "Bolt", "display_name": "Bolt (M8)"}, spec), "Bolt")

	def test_many2one_label_takes_the_name(self):
		self.assertEqual(label_value([12, "Acme Corp"]), "Acme Corp")
		self.assertEqual(label_value([[1, "A"], [2, "B"]]), "A, B")

	def test_label_falls_back_to_lookup_field(self):
		spec = ModelSpec(model="x.y", lookup_field="default_code")
		self.assertEqual(record_label({"default_code": "AL-1"}, spec), "AL-1")
		self.assertEqual(record_label({}, spec, fallback="fb"), "fb")


if __name__ == "__main__":
	unittest.main()
