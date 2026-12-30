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

"""The entity specs: defaults, overrides and tolerant label extraction. No server needed."""

import unittest

from foames.foames_adapters.maximo.entities import (
	DEFAULT_ENTITIES,
	record_id,
	record_label,
	spec_from_override,
)


class TestDefaults(unittest.TestCase):
	def test_only_defensible_mappings_ship(self):
		self.assertEqual(set(DEFAULT_ENTITIES), {"Asset", "Item", "Location"})
		self.assertEqual(DEFAULT_ENTITIES["Asset"].os_name, "mxapiasset")
		self.assertEqual(DEFAULT_ENTITIES["Asset"].key_fields, ("assetnum",))
		self.assertEqual(DEFAULT_ENTITIES["Item"].os_name, "mxapiitem")
		self.assertEqual(DEFAULT_ENTITIES["Location"].os_name, "mxapioperloc")
		# A Maximo work order is a maintenance order, not a production one: unmapped.
		self.assertNotIn("Work Order", DEFAULT_ENTITIES)


class TestOverrides(unittest.TestCase):
	def test_spec_from_row(self):
		spec = spec_from_override(
			{
				"object_structure": "mxapiwodetail",
				"key_fields": "wonum, description",
				"label_fields": "description,wonum",
			}
		)
		self.assertEqual(spec.os_name, "mxapiwodetail")
		self.assertEqual(spec.key_fields, ("wonum", "description"))
		self.assertEqual(spec.label_fields, ("description", "wonum"))

	def test_missing_structure_is_an_error(self):
		with self.assertRaises(ValueError):
			spec_from_override({"object_structure": "  "})

	def test_empty_field_lists_are_empty(self):
		spec = spec_from_override({"object_structure": "mxapiasset"})
		self.assertEqual(spec.key_fields, ())
		self.assertEqual(spec.label_fields, ())


class TestLabels(unittest.TestCase):
	def test_label_prefers_configured_fields(self):
		record = {"assetnum": "PUMP-101", "description": "Centrifugal pump", "status": "OPERATING"}
		self.assertEqual(record_label(record, ("description",)), "Centrifugal pump")

	def test_label_falls_back_to_common_keys(self):
		self.assertEqual(record_label({"wonum": "WO-1"}), "WO-1")

	def test_label_falls_back_to_fallback(self):
		self.assertEqual(record_label({}, fallback="external-1"), "external-1")
		self.assertEqual(record_label(None, fallback="external-1"), "external-1")

	def test_record_id_prefers_business_keys(self):
		self.assertEqual(record_id({"assetnum": "PUMP-101"}), "PUMP-101")
		self.assertEqual(record_id({"href": "https://x/y"}), "https://x/y")
		self.assertEqual(record_id({"href": "https://x/y", "assetnum": "PUMP-101"}), "PUMP-101")
		self.assertIsNone(record_id(None))


if __name__ == "__main__":
	unittest.main()
