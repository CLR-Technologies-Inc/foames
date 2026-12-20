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

"""OME descriptors and the twin conformance check: no site needed.

python -m unittest foames.foames_kernel.test_ome
"""

import unittest
from datetime import datetime

from foames.foames_kernel import ome

NOW = datetime(2026, 12, 20, 12, 0, 0)


def machine(**kw):
	values = {
		"doctype": "Machine",
		"name": "CNC-01",
		"sync_source": "machine events (cnc-01)",
		"last_synced_at": "2026-12-20 11:59:00",
		"cross_system_links": ["ERP-REF-1"],
	}
	values.update(kw)
	return ome.descriptor(**values)


class TestDescriptor(unittest.TestCase):
	def test_defaults(self):
		d = ome.descriptor(doctype="Facility Asset", name="AHU-1", default_type="Facility")
		self.assertEqual(d["ome_type"], "Facility")
		self.assertEqual(d["identifier"], "AHU-1")
		self.assertEqual(d["twin_level"], ome.DIGITAL_MODEL)
		self.assertIsNone(d["cross_system_links"])

	def test_declared_values_win(self):
		d = machine(ome_type="Environment", identifier="TAG-77", declared_level=ome.DIGITAL_TWIN)
		self.assertEqual(
			(d["ome_type"], d["identifier"], d["twin_level"]), ("Environment", "TAG-77", "Digital Twin")
		)
		self.assertTrue(d["level_declared"])

	def test_unknown_type_and_level_fall_back(self):
		d = machine(ome_type="Spaceship", declared_level="Hologram")
		self.assertEqual(d["ome_type"], "Equipment")
		self.assertEqual(d["twin_level"], ome.DIGITAL_SHADOW)
		self.assertFalse(d["level_declared"])

	def test_time_is_normalised(self):
		self.assertEqual(
			machine(last_synced_at="2026-12-20T11:59:00.123")["last_synced_at"], "2026-12-20 11:59:00"
		)
		self.assertIsNone(machine(last_synced_at="not a time")["last_synced_at"])


class TestCheck(unittest.TestCase):
	@staticmethod
	def rules(d, stale=900):
		return [f["rule"] for f in ome.findings_for(d, now=NOW, stale_after_seconds=stale)]

	def test_complete_record_has_no_findings(self):
		self.assertEqual(self.rules(machine()), [])

	def test_no_sync_source(self):
		self.assertEqual(self.rules(machine(sync_source=None, last_synced_at=None)), ["no-sync-source"])

	def test_declared_model_needs_no_source(self):
		self.assertEqual(self.rules(machine(sync_source=None, declared_level=ome.DIGITAL_MODEL)), [])

	def test_declared_shadow_without_source(self):
		found = ome.findings_for(
			machine(sync_source="", declared_level=ome.DIGITAL_SHADOW), now=NOW, stale_after_seconds=900
		)
		self.assertEqual([f["rule"] for f in found], ["no-sync-source"])
		self.assertIn("declared Digital Shadow", found[0]["message"])

	def test_never_synced_and_stale(self):
		self.assertEqual(self.rules(machine(last_synced_at=None)), ["never-synced"])
		self.assertEqual(self.rules(machine(last_synced_at="2026-12-20 10:00:00")), ["stale"])

	def test_own_threshold_wins(self):
		d = machine(last_synced_at="2026-12-20 10:00:00", stale_after_seconds=3 * 3600)
		self.assertEqual(self.rules(d), [])

	def test_cross_system_link_only_where_supported(self):
		self.assertEqual(self.rules(machine(cross_system_links=[None, ""])), ["no-cross-system-link"])
		self.assertEqual(self.rules(machine(cross_system_links=None)), [])

	def test_findings_cite_a_clause(self):
		for rule, (severity, clause) in ome.RULES.items():
			self.assertIn(severity, ("Info", "Warning"), rule)
			self.assertTrue(clause.startswith("ISO 23247-"), rule)

	def test_summary(self):
		result = ome.check(
			[
				machine(),
				machine(name="CNC-02", sync_source=None),
				ome.descriptor(
					doctype="Facility Asset",
					name="AHU-1",
					default_type="Facility",
					declared_level=ome.DIGITAL_MODEL,
				),
			],
			now=NOW,
			stale_after_seconds=900,
		)
		summary = result["summary"]
		self.assertEqual(summary["elements"], 3)
		self.assertEqual(summary["complete"], 2)
		self.assertEqual(summary["by_ome_type"], {"Equipment": 2, "Facility": 1})
		self.assertEqual(summary["by_twin_level"], {"Digital Model": 2, "Digital Shadow": 1})
		self.assertEqual(summary["by_rule"], {"no-sync-source": 1})


if __name__ == "__main__":
	unittest.main()
