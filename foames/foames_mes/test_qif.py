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

"""The QIF results reader: no site needed.

python -m unittest foames.foames_mes.test_qif

The fixture under test_data/ was written for these tests.
"""

import hashlib
import os
import unittest

from foames.foames_mes import qif

HERE = os.path.dirname(__file__)


def fixture() -> bytes:
	with open(os.path.join(HERE, "test_data", "qif_results_sample.qif"), "rb") as handle:
		return handle.read()


class TestParse(unittest.TestCase):
	def setUp(self):
		self.results = qif.parse(fixture())
		self.by_id = {m["id"]: m for m in self.results.measurements}

	def test_document_id_is_the_qpid(self):
		self.assertEqual(self.results.document_id, "9c1e2d4a-0b7f-4c35-a1d2-3e4f5a6b7c8d")

	def test_numeric_measurements_are_read(self):
		self.assertEqual(sorted(self.by_id), ["41", "42", "45"])
		bore = self.by_id["41"]
		self.assertEqual(bore["characteristic"], "Bore diameter")
		self.assertEqual(bore["characteristic_type"], "Diameter")
		self.assertAlmostEqual(bore["value"], 12.012)
		self.assertEqual(bore["unit"], "mm")
		self.assertEqual(bore["status"], "PASS")
		self.assertEqual(bore["timestamp"], "2026-12-20T09:10:00Z")
		self.assertAlmostEqual(bore["nominal"], 12.0)
		self.assertAlmostEqual(bore["tolerance_max"], 0.05)
		self.assertAlmostEqual(bore["tolerance_min"], -0.05)
		self.assertIsNone(bore["tolerance_is_limit"])

	def test_designator_names_an_unnamed_item_and_value_unit_wins(self):
		flat = self.by_id["42"]
		self.assertEqual(flat["characteristic"], "FLT-2")
		self.assertEqual(flat["unit"], "um")
		self.assertAlmostEqual(flat["tolerance_zone"], 0.02)
		self.assertEqual(flat["status"], "FAIL")
		# No time of its own: the results block's inspection end.
		self.assertEqual(flat["timestamp"], "2026-12-20T09:15:00Z")

	def test_a_named_part_without_a_serial_gets_none(self):
		doc = b"""<QIFDocument>
			<ActualComponent id="50"><SerialNumber>SN-50</SerialNumber></ActualComponent>
			<ActualComponent id="51"/>
			<MeasurementResults id="60">
				<ActualComponentIds><Id>50</Id><Id>51</Id></ActualComponentIds>
				<MeasuredCharacteristics>
					<DiameterCharacteristicMeasurement id="61">
						<Value>1.0</Value><ActualComponentId>51</ActualComponentId>
					</DiameterCharacteristicMeasurement>
					<DiameterCharacteristicMeasurement id="62"><Value>2.0</Value></DiameterCharacteristicMeasurement>
				</MeasuredCharacteristics>
			</MeasurementResults>
		</QIFDocument>"""
		by_id = {m["id"]: m for m in qif.parse(doc).measurements}
		self.assertIsNone(by_id["61"]["serial"])
		self.assertIsNone(by_id["62"]["serial"])  # two parts in the block: no guess

	def test_serial_from_block_or_measurement(self):
		self.assertEqual(self.by_id["41"]["serial"], "SN-0042")
		self.assertEqual(self.by_id["45"]["serial"], "SN-0043")

	def test_attribute_check_is_skipped_with_reason(self):
		self.assertEqual(len(self.results.skipped), 1)
		skipped = self.results.skipped[0]
		self.assertEqual(
			(skipped["id"], skipped["characteristic"], skipped["status"]), ("43", "Burr free", "PASS")
		)
		self.assertIn("no numeric value", skipped["reason"])

	def test_summary(self):
		summary = self.results.summary()
		self.assertEqual(summary["measurements"], 3)
		self.assertEqual(summary["serials"], ["SN-0042", "SN-0043"])


class TestEvents(unittest.TestCase):
	def test_events_follow_the_machine_event_format(self):
		events = qif.to_events(qif.parse(fixture()), source_id="CMM-1", timestamp="2026-12-20T12:00:00Z")
		self.assertEqual(len(events), 3)
		(first,) = [e for e in events if e["id"].endswith(":41")]
		self.assertEqual(first["machine"], "CMM-1")
		self.assertEqual(first["type"], "Measurement")
		self.assertEqual(first["name"], "Bore diameter")
		self.assertEqual(first["foames_unit"], "serial:SN-0042")
		self.assertEqual(first["unit"], "mm")
		self.assertEqual(first["qif"]["status"], "PASS")
		self.assertEqual(first["id"], "qif:CMM-1:9c1e2d4a-0b7f-4c35-a1d2-3e4f5a6b7c8d:40:41")
		# A measurement with no time of its own and no block time takes the fallback.
		(last,) = [e for e in events if e["id"].endswith(":45")]
		self.assertEqual(last["timestamp"], "2026-12-20T12:00:00Z")

	def test_ids_are_stable_so_a_reimport_is_a_duplicate(self):
		a = [e["id"] for e in qif.to_events(qif.parse(fixture()), source_id="CMM-1")]
		b = [e["id"] for e in qif.to_events(qif.parse(fixture()), source_id="CMM-1")]
		self.assertEqual(a, b)
		self.assertEqual(len(set(a)), len(a))

	def test_ids_differ_between_machines(self):
		a = {e["id"] for e in qif.to_events(qif.parse(fixture()), source_id="CMM-1")}
		b = {e["id"] for e in qif.to_events(qif.parse(fixture()), source_id="CMM-2")}
		self.assertFalse(a & b)

	def test_long_ids_are_hashed_to_fit(self):
		events = qif.to_events(qif.parse(fixture()), source_id="M" * 140)
		self.assertTrue(all(len(e["id"]) <= 140 for e in events))
		self.assertEqual(len({e["id"] for e in events}), len(events))

	def test_unit_type_and_prefix(self):
		events = qif.to_events(
			qif.parse(fixture()), source_id="CMM-1", unit_type="Work Order", name_prefix="cmm/"
		)
		self.assertTrue(all(e["name"].startswith("cmm/") for e in events))
		self.assertTrue(all(e["foames_unit"].startswith("work-order:") for e in events))

	def test_events_pass_the_intake_rules(self):
		from foames.foames_mes.gateway.mapping import normalise_event

		for event in qif.to_events(qif.parse(fixture()), source_id="CMM-1"):
			normalised = normalise_event(event, "Manual")
			self.assertEqual(normalised["event_type"], "Measurement")
			self.assertEqual(normalised["unit_type"], "Serial")


class TestRefusals(unittest.TestCase):
	def test_doctype_is_refused(self):
		with self.assertRaises(qif.QifError):
			qif.parse(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><QIFDocument/>')

	def test_utf16_doctype_is_refused(self):
		doc = '<?xml version="1.0" encoding="utf-16"?><!DOCTYPE QIFDocument><QIFDocument/>'
		with self.assertRaises(qif.QifError):
			qif.parse(doc.encode("utf-16"))
		entity = '<?xml version="1.0" encoding="utf-16"?><!DOCTYPE x [<!ENTITY a "b">]><QIFDocument/>'
		with self.assertRaises(qif.QifError):
			qif.parse(entity.encode("utf-16"))

	def test_qif2_actuals_are_refused(self):
		doc = (
			b"<QIFDocument><MeasurementResults><MeasuredCharacteristics><CharacteristicActuals>"
			b'<DiameterCharacteristicActual id="1"><Value>1.0</Value></DiameterCharacteristicActual>'
			b"</CharacteristicActuals></MeasuredCharacteristics></MeasurementResults></QIFDocument>"
		)
		with self.assertRaises(qif.QifError):
			qif.parse(doc)

	def test_wrong_root_and_bad_xml(self):
		with self.assertRaises(qif.QifError):
			qif.parse(b"<CAEXFile/>")
		with self.assertRaises(qif.QifError):
			qif.parse(b"<QIFDocument>")

	def test_document_without_qpid_gets_a_content_hash(self):
		doc = b"<QIFDocument><Results/></QIFDocument>"
		self.assertEqual(qif.parse(doc).document_id, hashlib.sha256(doc).hexdigest()[:32])


if __name__ == "__main__":
	unittest.main()
