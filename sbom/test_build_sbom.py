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

"""Tests for build_sbom.py. Standard library only: python -m unittest discover -s sbom"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_sbom

ENV_BOM = {
	"bomFormat": "CycloneDX",
	"specVersion": "1.7",
	"metadata": {
		"tools": {
			"components": [{"type": "application", "name": "cyclonedx-py", "version": "7.2.1"}],
		}
	},
	"components": [
		{"bom-ref": "frappe==15.0.0", "type": "library", "name": "frappe", "version": "15.0.0"},
		{"bom-ref": "requests==2.32.0", "type": "library", "name": "requests", "version": "2.32.0"},
		{"bom-ref": "paho-mqtt==2.1.0", "type": "library", "name": "paho_mqtt", "version": "2.1.0"},
		{"bom-ref": "asyncua==1.1.5", "type": "library", "name": "asyncua", "version": "1.1.5"},
		{"bom-ref": "cryptography==44.0.0", "type": "library", "name": "cryptography", "version": "44.0.0"},
		{"bom-ref": "pip==25.0", "type": "library", "name": "pip", "version": "25.0"},
	],
	"dependencies": [
		{"ref": "frappe==15.0.0", "dependsOn": ["requests==2.32.0"]},
		{"ref": "asyncua==1.1.5", "dependsOn": ["cryptography==44.0.0", "requests==2.32.0"]},
		{"ref": "requests==2.32.0"},
		{"ref": "paho-mqtt==2.1.0"},
		{"ref": "cryptography==44.0.0"},
		{"ref": "pip==25.0"},
	],
}


def build(env_bom=None):
	env_bom = ENV_BOM if env_bom is None else env_bom
	return build_sbom.build_bom(
		env_bom,
		build_sbom.load_json(build_sbom.HERE / "curated.json"),
		app_version="0.0.1",
		commit="abc123",
		frappe_line="v15",
		timestamp="2026-11-01T00:00:00Z",
	)


class TestBuildSbom(unittest.TestCase):
	def test_envelope_is_cyclonedx_1_7(self):
		bom = build()
		self.assertEqual(bom["specVersion"], "1.7")
		self.assertEqual(bom["$schema"], build_sbom.SCHEMA_URL)
		self.assertTrue(bom["serialNumber"].startswith("urn:uuid:"))
		self.assertEqual(bom["metadata"]["distributionConstraints"], {"tlp": "CLEAR"})

	def test_serial_number_is_stable_per_commit_and_frappe_line(self):
		serial = build()["serialNumber"]
		self.assertEqual(build()["serialNumber"], serial)
		other = build_sbom.build_bom(
			ENV_BOM,
			build_sbom.load_json(build_sbom.HERE / "curated.json"),
			app_version="0.0.1",
			commit="abc123",
			frappe_line="v16",
			timestamp="2026-11-01T00:00:00Z",
		)
		self.assertNotEqual(build()["serialNumber"], other["serialNumber"])

	def test_subject_is_foames_with_license_and_commit(self):
		root = build()["metadata"]["component"]
		self.assertEqual(root["bom-ref"], "foames")
		self.assertEqual(root["licenses"][0]["license"]["id"], "Apache-2.0")
		self.assertIn({"name": "foames:git:commit", "value": "abc123"}, root["properties"])
		self.assertEqual(root["purl"], "pkg:github/clr-technologies-inc/foames@abc123")

	def test_scopes_follow_the_graph(self):
		scopes = {c["name"]: c.get("scope") for c in build()["components"]}
		self.assertEqual(scopes["frappe"], "required")
		self.assertEqual(scopes["requests"], "required")  # needed by Frappe and by asyncua
		self.assertEqual(scopes["paho_mqtt"], "optional")
		self.assertEqual(scopes["asyncua"], "optional")
		self.assertEqual(scopes["cryptography"], "optional")  # only via asyncua
		self.assertEqual(scopes["pip"], "excluded")  # in the scan venv only
		self.assertEqual(scopes["erpnext"], "optional")

	def test_root_depends_on_frappe_optionals_crypto_and_services(self):
		bom = build()
		root = next(
			d for d in bom["dependencies"] if d["ref"] == "foames"
		)  # skipcq: PTC-W0063 -- lookup: StopIteration is the intended failure signal
		for ref in (
			"frappe==15.0.0",
			"paho-mqtt==2.1.0",
			"asyncua==1.1.5",
			"pkg:github/frappe/erpnext",
			"crypto:algorithm:hmac-sha256",
			"service:sap-s4hana",
		):
			self.assertIn(ref, root["dependsOn"])
		self.assertNotIn("pip==25.0", root["dependsOn"])

	def test_exposed_services_are_provided_not_depended_on(self):
		root = next(
			d for d in build()["dependencies"] if d["ref"] == "foames"
		)  # skipcq: PTC-W0063 -- lookup: StopIteration is the intended failure signal
		for ref in ("service:machine-event-webhook", "service:s4hana-idoc-receiver"):
			self.assertIn(ref, root["provides"])
			self.assertNotIn(ref, root["dependsOn"])
		self.assertIn("service:oauth-token-endpoint", root["dependsOn"])

	def test_machine_data_flows_out_of_the_broker_and_opcua_server(self):
		services = {s["bom-ref"]: s for s in build()["services"]}
		for ref in ("service:mqtt-broker", "service:opcua-server"):
			self.assertEqual(services[ref]["data"][0]["flow"], "outbound")
			self.assertNotIn("authenticated", services[ref])  # depends on configuration
		self.assertEqual(services["service:machine-event-webhook"]["data"][0]["flow"], "inbound")

	def test_a_different_resolution_gets_a_new_serial_number(self):
		changed = json.loads(json.dumps(ENV_BOM))
		changed["components"][1]["version"] = "2.32.1"
		self.assertNotEqual(build()["serialNumber"], build(changed)["serialNumber"])

	def test_every_reference_resolves(self):
		bom = build()
		refs = {c["bom-ref"] for c in bom["components"]}
		refs |= {s["bom-ref"] for s in bom["services"]}
		refs |= {t["bom-ref"] for t in bom["metadata"]["tools"]["components"]}
		refs |= {bom["metadata"]["component"]["bom-ref"], bom["metadata"]["supplier"]["bom-ref"]}
		for dependency in bom["dependencies"]:
			self.assertIn(dependency["ref"], refs)
			for target in dependency.get("dependsOn", []) + dependency.get("provides", []):
				self.assertIn(target, refs)
		for citation in bom["citations"]:
			self.assertIn(citation["attributedTo"], refs)
			self.assertEqual(len([k for k in ("pointers", "expressions") if k in citation]), 1)
		# CBOM cross-references: cipher suites, pinned material and key algorithms name real assets.
		for component in bom["components"]:
			props = component.get("cryptoProperties") or {}
			protocol = props.get("protocolProperties") or {}
			for suite in protocol.get("cipherSuites", []):
				for ref in suite["algorithms"]:
					self.assertIn(ref, refs, suite["name"])
			for ref in protocol.get("cryptoRefArray", []):
				self.assertIn(ref, refs)
			material = props.get("relatedCryptoMaterialProperties") or {}
			if "algorithmRef" in material:
				self.assertIn(material["algorithmRef"], refs)

	def test_bom_refs_are_unique(self):
		bom = build()
		refs = [c["bom-ref"] for c in bom["components"]]
		refs += [s["bom-ref"] for s in bom["services"]]
		refs += [t["bom-ref"] for t in bom["metadata"]["tools"]["components"]]
		refs += [bom["metadata"]["component"]["bom-ref"], bom["metadata"]["supplier"]["bom-ref"]]
		refs += [c["bom-ref"] for c in bom["citations"]]
		self.assertEqual(len(refs), len(set(refs)))

	def test_scanner_is_cited_for_the_inventory(self):
		bom = build()
		inventory = next(
			c for c in bom["citations"] if c["bom-ref"] == "citation:inventory"
		)  # skipcq: PTC-W0063 -- lookup: StopIteration is the intended failure signal
		self.assertEqual(inventory["attributedTo"], "tool:cyclonedx-py")
		cited = [bom["components"][int(p.rsplit("/", 1)[1])]["name"] for p in inventory["pointers"]]
		self.assertEqual(sorted(cited), sorted(c["name"] for c in ENV_BOM["components"]))

	def test_without_a_scan_frappe_is_still_declared(self):
		bom = build({})
		names = {c["name"]: c for c in bom["components"]}
		self.assertEqual(names["frappe"]["scope"], "required")
		citations = {c["bom-ref"]: c for c in bom["citations"]}
		self.assertNotIn("citation:inventory", citations)
		index = next(
			i for i, c in enumerate(bom["components"]) if c["name"] == "frappe"
		)  # skipcq: PTC-W0063 -- lookup: StopIteration is the intended failure signal
		self.assertEqual(citations["citation:fallback"]["pointers"], [f"/components/{index}"])
		self.assertEqual(citations["citation:fallback"]["attributedTo"], build_sbom.TOOL_REF)

	def test_crypto_assets_use_1_7_algorithm_families(self):
		crypto = [c for c in build()["components"] if c["type"] == "cryptographic-asset"]
		families = {
			c["name"]: c["cryptoProperties"]["algorithmProperties"]["algorithmFamily"]
			for c in crypto
			if c["cryptoProperties"]["assetType"] == "algorithm"
		}
		self.assertEqual(
			families,
			{
				"HMAC-SHA256": "HMAC",
				"SHA-256": "SHA-2",
				"RSA-OAEP (SHA-1)": "RSAES-OAEP",
				"RSA-OAEP (SHA-256)": "RSAES-OAEP",
				"RSA PKCS#1 v1.5 with SHA-256": "RSASSA-PKCS1",
				"RSA-PSS with SHA-256": "RSASSA-PSS",
				"AES-256-CBC": "AES",
				"AES-128-CBC": "AES",
				"P_SHA256 key derivation": "HMAC",
			},
		)

	def test_opcua_secure_channel_lists_the_offered_policies(self):
		bom = build()
		channel = next(
			c for c in bom["components"] if c["bom-ref"] == "crypto:protocol:opcua-secure-channel"
		)  # skipcq: PTC-W0063 -- lookup: StopIteration is the intended failure signal
		suites = {s["name"]: s for s in channel["cryptoProperties"]["protocolProperties"]["cipherSuites"]}
		self.assertEqual(set(suites), {"Basic256Sha256", "Aes128_Sha256_RsaOaep", "Aes256_Sha256_RsaPss"})
		for name, suite in suites.items():
			self.assertEqual(suite["identifiers"], [f"http://opcfoundation.org/UA/SecurityPolicy#{name}"])
			self.assertIn("crypto:algorithm:hmac-sha256", suite["algorithms"])
			self.assertIn("crypto:algorithm:p-sha256", suite["algorithms"])
			# Every policy keeps RSA PKCS#1 v1.5 with SHA-256 as its certificate signature algorithm.
			self.assertIn("crypto:algorithm:rsa-pkcs1v15-sha256", suite["algorithms"])
		self.assertIn("crypto:algorithm:rsa-pss-sha256", suites["Aes256_Sha256_RsaPss"]["algorithms"])
		self.assertIn("crypto:algorithm:aes-128-cbc", suites["Aes128_Sha256_RsaOaep"]["algorithms"])
		# The policies in the CBOM are exactly the ones the gateway offers.
		gateway = (build_sbom.REPO_ROOT / "foames/foames_mes/gateway/opcua.py").read_text(encoding="utf-8")
		for name in suites:
			self.assertIn(f'"{name}"', gateway)
		self.assertNotIn("Basic128Rsa15", str(suites))
		# The OPC UA service entry describes the configurable security, not a missing one.
		service = next(
			s for s in bom["services"] if s["bom-ref"] == "service:opcua-server"
		)  # skipcq: PTC-W0063 -- lookup: StopIteration is the intended failure signal
		self.assertIn("SignAndEncrypt", service["description"])
		self.assertNotIn("No OPC UA message security", service["description"])

	def test_curated_source_locations_exist(self):
		curated = build_sbom.load_json(build_sbom.HERE / "curated.json")
		for asset in curated["cryptographic_assets"]:
			for prop in asset.get("properties", []):
				if prop["name"] == "foames:crypto:sourceLocation":
					self.assertTrue((build_sbom.REPO_ROOT / prop["value"]).is_file(), prop["value"])

	@staticmethod
	def test_output_is_json_serialisable():
		json.dumps(build())


if __name__ == "__main__":
	unittest.main()
