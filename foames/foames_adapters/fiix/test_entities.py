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

"""The Fiix entity specs: defaults, overrides and record extraction. No Fiix tenant needed."""

import unittest

from foames.foames_adapters.fiix.entities import (
	DEFAULT_ENTITIES,
	record_id,
	record_label,
	spec_from_override,
)


class TestSpecs(unittest.TestCase):
	def test_defaults(self):
		self.assertEqual(DEFAULT_ENTITIES["Asset"].class_name, "Asset")
		self.assertEqual(DEFAULT_ENTITIES["Location"].class_name, "Asset")
		# A Fiix work order is maintenance, not production: deliberately unmapped.
		self.assertNotIn("Work Order", DEFAULT_ENTITIES)

	def test_override_needs_a_class_name(self):
		with self.assertRaises(ValueError):
			spec_from_override({"class_name": " "})

	def test_override_builds_a_spec(self):
		spec = spec_from_override({"class_name": "WorkOrder", "label_field": "strCode"})
		self.assertEqual(spec.class_name, "WorkOrder")
		self.assertEqual(spec.label_field, "strCode")

	def test_override_defaults_the_label_field(self):
		spec = spec_from_override({"class_name": "User"})
		self.assertEqual(spec.label_field, "strName")


class TestRecords(unittest.TestCase):
	def test_record_id(self):
		self.assertEqual(record_id({"id": 42}), "42")
		self.assertIsNone(record_id({}))
		self.assertIsNone(record_id(None))

	def test_label_prefers_the_configured_field(self):
		record = {"strName": "Compressor-101", "strCode": "A-7"}
		self.assertEqual(record_label(record, "strCode"), "A-7")

	def test_label_falls_back_through_the_common_fields(self):
		self.assertEqual(record_label({"strCode": "A-7"}), "A-7")
		self.assertEqual(record_label({"strDescription": "A pump"}), "A pump")
		self.assertEqual(record_label({"id": 9}), "9")

	def test_label_uses_the_fallback(self):
		self.assertEqual(record_label({}, fallback="external"), "external")
		self.assertEqual(record_label(None, fallback="external"), "external")


if __name__ == "__main__":
	unittest.main()
