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

"""AutomationML export and import of the topology graph: no site needed.

python -m unittest foames.foames_topology.test_automationml

The fixture under test_data/ was written for these tests.
"""

import os
import unittest
from datetime import datetime

from defusedxml import ElementTree as ET

from foames.foames_topology import automationml as aml
from foames.foames_topology import graph as topo
from foames.foames_topology import ingest

HERE = os.path.dirname(__file__)
NS = "{http://www.dke.de/CAEX}"


def fixture() -> bytes:
	with open(os.path.join(HERE, "test_data", "automationml_line.aml"), "rb") as handle:
		return handle.read()


def sample_graph():
	assets = [
		{"asset_id": "site:plant", "kind": "Site", "title": "Plant"},
		{"asset_id": "line:L1", "kind": "Line", "parent_asset": "site:plant", "title": "Line 1"},
		{
			"asset_id": "machine:CNC-01",
			"kind": "Machine",
			"parent_asset": "line:L1",
			"status": "Running",
			"tenant": "Plant A",
			"title": "CNC",
		},
		{"asset_id": "pid:TT-101", "kind": "Instrument", "parent_asset": "machine:CNC-01"},
		{"asset_id": "machine:CNC-02", "kind": "Machine", "parent_asset": "line:L1", "title": "CNC"},
		{"asset_id": "signal:TT-101", "kind": "Signal"},
		{"asset_id": "kpi:oee", "kind": "KPI"},
	]
	links = [
		{"from_asset": "machine:CNC-01", "to_asset": "machine:CNC-02", "link_type": "Material Flow"},
		{"from_asset": "signal:TT-101", "to_asset": "kpi:oee", "link_type": "Derives"},
	]
	bindings = [
		{"signal": "signal:TT-101", "physical_asset": "pid:TT-101", "direction": "Read", "unit": "degC"}
	]
	graph = topo.build_graph(assets, links, bindings, now=datetime(2026, 12, 20, 12, 0))
	out = topo.graph_dict(graph, with_layout=False, with_findings=False)
	return out["nodes"], out["edges"]


class TestExport(unittest.TestCase):
	def setUp(self):
		self.nodes, self.edges = sample_graph()
		self.text = aml.to_caex(
			self.nodes, self.edges, written_at="2026-12-20T12:00:00", origin_version="0.4.0"
		)
		self.root = ET.fromstring(self.text.encode())

	def test_is_caex_3(self):
		self.assertEqual(self.root.tag, f"{NS}CAEXFile")
		self.assertEqual(self.root.get("SchemaVersion"), "3.0")
		info = self.root.find(f"{NS}SourceDocumentInformation")
		self.assertEqual(info.get("OriginName"), "FoaMES")
		self.assertEqual(info.get("LastWritingDateTime"), "2026-12-20T12:00:00")

	def test_containment_is_nesting(self):
		line = self.root.find(f".//{NS}InternalElement[@Name='Line 1']")
		names = [e.get("Name") for e in line.findall(f"{NS}InternalElement")]
		# A sibling title clash is made unique with the asset id.
		self.assertEqual(names, ["CNC", "CNC (machine:CNC-02)"])
		machine = line.find(f"{NS}InternalElement[@Name='CNC']")
		self.assertEqual([e.get("Name") for e in machine.findall(f"{NS}InternalElement")], ["pid:TT-101"])

	def test_ids_are_stable_and_unique(self):
		again = aml.to_caex(self.nodes, self.edges, written_at="2026-12-20T12:00:00", origin_version="0.4.0")
		self.assertEqual(self.text, again)
		ids = [e.get("ID") for e in self.root.iter() if e.get("ID")]
		self.assertEqual(len(ids), len(set(ids)))

	def test_links_and_bindings_are_internal_links(self):
		names = sorted(link.get("Name").split(":")[0] for link in self.root.iter(f"{NS}InternalLink"))
		self.assertEqual(names, ["Derives", "Material Flow", "Measured At"])
		interfaces = {e.get("ID") for e in self.root.iter(f"{NS}ExternalInterface")}
		for link in self.root.iter(f"{NS}InternalLink"):
			self.assertIn(link.get("RefPartnerSideA"), interfaces)
			self.assertIn(link.get("RefPartnerSideB"), interfaces)

	def test_roles(self):
		line = self.root.find(f".//{NS}InternalElement[@Name='Line 1']")
		self.assertTrue(line.find(f"{NS}RoleRequirements").get("RefBaseRoleClassPath").endswith("/Structure"))

	def test_round_trip(self):
		report = aml.from_caex(self.text)
		self.assertEqual(report["rejected"], [])
		by_id = {a["asset_id"]: a for a in report["assets"]}
		self.assertEqual(set(by_id), {n["id"] for n in self.nodes})
		self.assertEqual(by_id["machine:CNC-01"]["parent_asset"], "line:L1")
		self.assertEqual(by_id["machine:CNC-01"]["status"], "Running")
		self.assertEqual(by_id["kpi:oee"]["layer"], "Data")
		self.assertNotIn("parent_asset", by_id["site:plant"])
		links = {(x["from_asset"], x["link_type"], x["to_asset"]) for x in report["links"]}
		self.assertEqual(
			links,
			{("machine:CNC-01", "Material Flow", "machine:CNC-02"), ("signal:TT-101", "Derives", "kpi:oee")},
		)
		self.assertEqual(
			report["bindings"],
			[{"signal": "signal:TT-101", "physical_asset": "pid:TT-101", "direction": "Read"}],
		)


class TestImport(unittest.TestCase):
	def setUp(self):
		self.report = aml.from_caex(fixture())
		self.by_title = {a["title"]: a for a in self.report["assets"]}

	def test_ids_are_name_paths(self):
		self.assertEqual(self.by_title["Robot R1"]["asset_id"], "aml:Plant/Line 1/Robot R1")
		self.assertEqual(self.by_title["Robot R1"]["parent_asset"], "aml:Plant/Line 1")

	def test_kinds_from_roles_and_attributes(self):
		self.assertEqual(self.by_title["Line 1"]["kind"], "Area")
		self.assertEqual(self.by_title["Robot R1"]["kind"], "Machine")
		self.assertEqual(self.by_title["Conveyor C1"]["kind"], "Equipment")
		self.assertEqual(self.by_title["PLC"]["kind"], "Host")

	def test_other_attributes_are_kept(self):
		self.assertEqual(self.by_title["Robot R1"]["attributes"]["Manufacturer"], "Example Robotics")
		self.assertEqual(self.by_title["Robot R1"]["attributes"]["aml_id"], "e-robot")

	def test_links_resolve_both_reference_styles(self):
		links = {
			(x["from_asset"].rsplit("/", 1)[-1], x["link_type"], x["to_asset"].rsplit("/", 1)[-1])
			for x in self.report["links"]
		}
		self.assertEqual(
			links, {("Robot R1", "Material Flow", "Conveyor C1"), ("PLC", "Wiring", "Conveyor C1")}
		)

	def test_unresolved_link_is_reported(self):
		self.assertEqual([r["id"] for r in self.report["rejected"]], ["dangling"])

	def test_report_passes_the_collector_rules(self):
		report = {"provider": "automationml", **{k: self.report[k] for k in ("assets", "links", "bindings")}}
		clean = ingest.normalize_report(report, {})
		self.assertEqual(clean["rejected"], [])
		self.assertEqual(len(clean["assets"]), 4)
		self.assertEqual(len(clean["links"]), 2)


class TestRefusals(unittest.TestCase):
	def test_doctype_is_refused(self):
		with self.assertRaises(aml.AutomationMLError):
			aml.from_caex(b'<!DOCTYPE x [<!ENTITY a "b">]><CAEXFile/>')

	def test_wrong_root(self):
		with self.assertRaises(aml.AutomationMLError):
			aml.from_caex(b"<QIFDocument/>")


if __name__ == "__main__":
	unittest.main()
