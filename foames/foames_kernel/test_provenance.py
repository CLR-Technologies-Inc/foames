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

"""The W3C PROV mapping of a signed write: no site needed.

python -m unittest foames.foames_kernel.test_provenance
"""

import hashlib
import json
import re
import unittest

from foames.foames_kernel import provenance as prov

SITE = "https://mes.example.com"
PW = "site:pending-write/PW-0000007"

PENDING = {
	"name": "PW-0000007",
	"status": "Executed",
	"connector": "TEST_SCADA",
	"kind": "Registered Action",
	"action": "test.record",
	"requested_by": "agent@example.com",
	"requested_at": "2026-12-24 09:00:00.000001",
	"request_source": "request_write",
	"reference_doctype": None,
	"reference_name": None,
	"work_order": "WO-77",
	"job_card": "",
	"process_run": "",
	"machine": "PRESS 1",
	"sequence_group": "",
	"summary": "Setpoint 42 on press 1",
	"payload_hash": "a" * 64,
	"signed_by": "signer@example.com",
	"signed_by_name": "Sam Signer",
	"signed_at": "2026-12-24 09:05:00",
	"signature_meaning": "Approved",
	"signature_reason": "Checked against the work order",
	"signature_hash": "b" * 64,
	"result": '{"recorded": "setpoint 42"}',
	"error": None,
}


def entry(n, event, user, minute, reason=""):
	return {
		"name": f"WAL-{n:010d}",
		"event": event,
		"timestamp": f"2026-12-24 09:{minute:02d}:00",
		"user": user,
		"full_name": "",
		"reason": reason,
		"machine": "PRESS 1",
		"entry_hash": f"{n}" * 4,
		"previous_hash": f"{n - 1}" * 4 if n > 1 else "",
	}


AUDIT = [
	entry(1, "Held for Sign-off", "agent@example.com", 0),
	entry(2, "Signature Failed", "signer@example.com", 3, "The password did not match"),
	entry(3, "Signed", "signer@example.com", 5, "Checked against the work order"),
	entry(4, "Executed", "signer@example.com", 5),
	entry(5, "Policy Changed", "admin@example.com", 6),
]
NAMES = {"agent@example.com": "Floor Agent", "signer@example.com": "Sam Signer"}


def relations(doc, kind):
	return list(doc.get(kind, {}).values())


def has(doc, kind, **args):
	wanted = {f"prov:{key}": value for key, value in args.items()}
	return any(all(rel.get(k) == v for k, v in wanted.items()) for rel in relations(doc, kind))


FULL = object()  # build() without an audit argument uses the full AUDIT trail


def build(pending=None, audit=FULL, **kwargs):
	kwargs.setdefault("names", NAMES)
	kwargs.setdefault("tz", "UTC")
	entries = list(AUDIT) if audit is FULL else audit
	return prov.write_provenance(pending or PENDING, entries, site_url=SITE, **kwargs)


class TestSignedWriteChain(unittest.TestCase):
	def setUp(self):
		self.doc = build().to_json()

	def test_prefixes_expand_to_the_site_and_the_vocabulary(self):
		self.assertEqual(self.doc["prefix"]["site"], SITE + "/app/")
		self.assertEqual(self.doc["prefix"]["foames"], prov.FOAMES_NS)

	def test_pending_write_is_generated_by_the_request_and_attributed_to_the_requester(self):
		entity = self.doc["entity"][PW]
		self.assertEqual(entity["prov:type"], {"$": "foames:PendingWrite", "type": "prov:QUALIFIED_NAME"})
		self.assertEqual(entity["foames:payloadHash"], "a" * 64)
		self.assertEqual(entity["foames:workOrder"], "WO-77")
		self.assertEqual(entity["foames:machine"]["$"], "site:machine/PRESS%201")
		self.assertTrue(has(self.doc, "wasGeneratedBy", entity=PW, activity=PW + "#request"))
		self.assertTrue(has(self.doc, "wasAttributedTo", entity=PW, agent="site:user/agent@example.com"))
		self.assertTrue(
			has(
				self.doc,
				"wasAssociatedWith",
				activity=PW + "#request",
				agent="site:connector-write-policy/TEST_SCADA",
			)
		)

	def test_signature_is_derived_from_the_write_and_attributed_to_the_signer(self):
		signature = PW + "#signature"
		self.assertEqual(self.doc["entity"][signature]["foames:meaning"], "Approved")
		self.assertEqual(self.doc["entity"][signature]["foames:signatureHash"], "b" * 64)
		self.assertEqual(
			self.doc["entity"][signature]["foames:signedAt"],
			{"$": "2026-12-24T09:05:00+00:00", "type": "xsd:dateTime"},
		)
		self.assertTrue(has(self.doc, "used", activity=PW + "#sign-off", entity=PW))
		self.assertTrue(has(self.doc, "wasGeneratedBy", entity=signature, activity=PW + "#sign-off"))
		self.assertTrue(has(self.doc, "wasDerivedFrom", generatedEntity=signature, usedEntity=PW))
		self.assertTrue(
			has(self.doc, "wasAttributedTo", entity=signature, agent="site:user/signer@example.com")
		)
		self.assertTrue(has(self.doc, "wasInformedBy", informed=PW + "#sign-off", informant=PW + "#request"))

	def test_execution_follows_the_signature_as_its_plan_on_behalf_of_the_requester(self):
		execution = PW + "#execution"
		self.assertTrue(
			has(
				self.doc,
				"wasAssociatedWith",
				activity=execution,
				agent="foames:write-gate",
				plan=PW + "#signature",
			)
		)
		self.assertTrue(
			has(
				self.doc,
				"actedOnBehalfOf",
				delegate="foames:write-gate",
				responsible="site:user/agent@example.com",
				activity=execution,
			)
		)
		result = self.doc["entity"][PW + "#result"]
		expected = hashlib.sha256(PENDING["result"].encode()).hexdigest()
		self.assertEqual(result["foames:resultHash"], expected)
		self.assertTrue(has(self.doc, "wasDerivedFrom", generatedEntity=PW + "#result", usedEntity=PW))

	def test_each_activity_names_its_audit_entry_and_hash(self):
		request = self.doc["activity"][PW + "#request"]
		self.assertEqual(request["prov:startTime"], "2026-12-24T09:00:00+00:00")
		self.assertEqual(request["foames:auditEntry"]["$"], "site:write-audit-log/WAL-0000000001")
		self.assertEqual(request["foames:entryHash"], "1111")
		self.assertEqual(self.doc["activity"][PW + "#sign-off"]["foames:previousHash"], "2222")

	def test_failed_attempt_is_recorded_without_a_signature(self):
		attempt = self.doc["activity"][PW + "#attempt"]
		self.assertEqual(attempt["foames:reason"], "The password did not match")
		self.assertFalse(has(self.doc, "wasGeneratedBy", activity=PW + "#attempt"))

	def test_events_outside_the_write_are_left_out(self):
		labels = [a["prov:label"] for a in self.doc["activity"].values()]
		self.assertNotIn("Policy Changed", labels)
		self.assertNotIn("site:user/admin@example.com", self.doc["agent"])

	def test_people_are_persons_with_their_names(self):
		agent = self.doc["agent"]["site:user/signer@example.com"]
		self.assertEqual(agent["prov:type"]["$"], "prov:Person")
		self.assertEqual(agent["prov:label"], "Sam Signer")

	def test_serialises_as_json(self):
		self.assertEqual(json.loads(build().to_json_text()), self.doc)


class TestOtherOutcomes(unittest.TestCase):
	def test_rejection_invalidates_the_write(self):
		pending = {**PENDING, "status": "Rejected", "signature_meaning": "Rejected", "result": None}
		audit = [
			entry(1, "Held for Sign-off", "agent@example.com", 0),
			entry(2, "Rejected", "signer@example.com", 5),
		]
		doc = build(pending, audit).to_json()
		self.assertTrue(has(doc, "wasInvalidatedBy", entity=PW, activity=PW + "#sign-off"))
		self.assertNotIn(PW + "#execution", doc["activity"])

	def test_outbox_posting_is_derived_from_its_row_and_released_by_the_connector(self):
		pending = {
			**PENDING,
			"kind": "Outbox Posting",
			"status": "Released",
			"reference_doctype": "ERPNext Outbox",
			"reference_name": "EOB-1",
			"result": None,
		}
		audit = [
			entry(1, "Held for Sign-off", "agent@example.com", 0),
			entry(2, "Signed", "signer@example.com", 5),
			entry(3, "Released to Send", "Administrator", 6),
		]
		doc = build(pending, audit).to_json()
		row = "site:erpnext-outbox/EOB-1"
		self.assertEqual(doc["entity"][row]["prov:type"]["$"], "foames:OutboxPosting")
		self.assertTrue(has(doc, "wasDerivedFrom", generatedEntity=PW, usedEntity=row))
		self.assertTrue(
			has(
				doc,
				"wasAssociatedWith",
				activity=PW + "#release",
				agent="site:connector-write-policy/TEST_SCADA",
				plan=PW + "#signature",
			)
		)

	def test_hidden_reference_is_left_out_and_counted(self):
		pending = {
			**PENDING,
			"kind": "Outbox Posting",
			"reference_doctype": "ERPNext Outbox",
			"reference_name": "EOB-1",
		}
		doc = build(pending, reference_visible=False, withheld=1).to_json()
		self.assertNotIn("site:erpnext-outbox/EOB-1", doc["entity"])
		self.assertEqual(doc["entity"][PW]["foames:withheld"], 1)
		self.assertNotIn("EOB-1", json.dumps(doc))

	def test_without_the_audit_log_the_chain_comes_from_the_pending_write(self):
		doc = build(audit=None).to_json()
		self.assertFalse(doc["entity"][PW]["foames:auditIncluded"])
		self.assertIn(PW + "#sign-off", doc["activity"])
		self.assertIn(PW + "#execution", doc["activity"])
		self.assertNotIn(PW + "#attempt", doc["activity"])
		self.assertNotIn("WAL-", json.dumps(doc))

	def test_withdrawal_invalidates_the_write(self):
		audit = [
			entry(1, "Held for Sign-off", "agent@example.com", 0),
			entry(2, "Withdrawn", "Administrator", 1),
		]
		pending = {**PENDING, "status": "Withdrawn", "signed_by": None, "result": None}
		doc = build(pending, audit).to_json()
		self.assertTrue(has(doc, "wasInvalidatedBy", entity=PW, activity=PW + "#withdrawal"))
		self.assertNotIn(PW + "#signature", doc["entity"])

	def test_failed_execution_carries_the_error_and_no_result(self):
		pending = {**PENDING, "status": "Failed", "result": None, "error": "Setpoint out of range"}
		audit = [*AUDIT[:3], entry(4, "Execution Failed", "signer@example.com", 5, "Setpoint out of range")]
		doc = build(pending, audit).to_json()
		self.assertEqual(doc["activity"][PW + "#execution"]["foames:error"], "Setpoint out of range")
		self.assertNotIn(PW + "#result", doc["entity"])
		self.assertFalse(has(doc, "actedOnBehalfOf", activity=PW + "#execution"))

	def test_mcp_tool_call_request_is_marked_as_an_agent_tool_call(self):
		doc = build({**PENDING, "kind": "MCP Tool Call", "connector": "mcp"}).to_json()
		types = [t["$"] for t in doc["activity"][PW + "#request"]["prov:type"]]
		self.assertEqual(types, ["foames:WriteRequest", "foames:AgentToolCall"])

	def test_repeated_release_gets_its_own_activity(self):
		audit = [
			entry(1, "Held for Sign-off", "agent@example.com", 0),
			entry(2, "Signed", "signer@example.com", 5),
			entry(3, "Released to Send", "Administrator", 6),
			entry(4, "Released to Send", "Administrator", 7),
		]
		doc = build({**PENDING, "status": "Released"}, audit).to_json()
		self.assertIn(PW + "#release", doc["activity"])
		self.assertIn(PW + "#release-2", doc["activity"])


# A small PROV-N reader: enough to check every statement is well formed and every identifier it
# uses is declared or a bound prefix.
STATEMENT = re.compile(r"^  (\w+)\((.*)\)$")
QNAME = re.compile(r"^[A-Za-z_][\w.-]*:[^\s,()\[\]=\"']*$")


class TestProvN(unittest.TestCase):
	def setUp(self):
		self.text = build().to_provn()
		self.lines = self.text.splitlines()

	def test_document_frame_and_prefixes(self):
		self.assertEqual(self.lines[0], "document")
		self.assertEqual(self.lines[-1], "endDocument")
		self.assertIn(f"  prefix site <{SITE}/app/>", self.lines)
		self.assertIn(f"  prefix foames <{prov.FOAMES_NS}>", self.lines)

	def test_every_statement_is_well_formed(self):
		kinds = {"entity", "activity", "agent", *prov.RELATION_ARGS}
		count = 0
		for line in self.lines[1:-1]:
			if not line.strip() or line.startswith("  prefix "):
				continue
			match = STATEMENT.match(line)
			self.assertIsNotNone(match, line)
			self.assertIn(match.group(1), kinds, line)
			head = match.group(2).split(", [", 1)[0]
			for term in head.split(", "):
				if term == "-" or re.match(r"^\d{4}-\d\d-\d\dT", term):
					continue
				self.assertRegex(term, QNAME, line)
				self.assertIn(term.split(":", 1)[0], ("site", "foames", "prov"), line)
			count += 1
		self.assertGreater(count, 20)

	def test_relations_with_optional_arguments_use_markers(self):
		self.assertIn(f"  wasAttributedTo({PW}, site:user/agent@example.com)", self.lines)
		self.assertTrue(
			any(
				line.startswith(f"  wasDerivedFrom({PW}#signature, {PW}, {PW}#sign-off, -, -)")
				for line in self.lines
			)
		)

	def test_literals_are_typed_and_escaped(self):
		doc = build({**PENDING, "summary": 'Set "42"\nnow'})
		text = doc.to_provn()
		self.assertIn('prov:label="Set \\"42\\"\\nnow"', text)
		self.assertIn('foames:signedAt="2026-12-24T09:05:00+00:00" %% xsd:dateTime', text)
		self.assertIn("prov:type='foames:PendingWrite'", text)
		self.assertIn('foames:auditIncluded="true" %% xsd:boolean', text)


class TestHelpers(unittest.TestCase):
	def test_local_names_are_escaped(self):
		self.assertEqual(prov.local_name("a b,c"), "a%20b%2Cc")
		self.assertEqual(prov.local_name("x@example.com"), "x@example.com")
		self.assertEqual(prov.local_name("end."), "end%2E")
		self.assertEqual(prov.record_id("Write Audit Log", "WAL-1"), "site:write-audit-log/WAL-1")

	def test_datetimes(self):
		self.assertIsNone(prov.xsd_datetime(None))
		self.assertEqual(prov.xsd_datetime("2026-12-24 09:00:00"), "2026-12-24T09:00:00")
		self.assertEqual(
			prov.xsd_datetime("2026-07-01 12:00:00", "America/New_York"), "2026-07-01T12:00:00-04:00"
		)

	def test_formats(self):
		self.assertEqual(prov.normalise_format(None), prov.PROV_JSON)
		self.assertEqual(prov.normalise_format("PROV-N"), prov.PROV_N)
		self.assertEqual(prov.normalise_format("provn"), prov.PROV_N)
		self.assertEqual(prov.normalise_format("json"), prov.PROV_JSON)
		with self.assertRaises(ValueError):
			prov.normalise_format("turtle")
		self.assertIsInstance(prov.render(build(), "prov-n"), str)
		self.assertIsInstance(prov.render(build()), dict)

	def test_unknown_relation_is_refused(self):
		with self.assertRaises(ValueError):
			prov.ProvDocument().relate("wasFriendsWith", a="x")


if __name__ == "__main__":
	unittest.main()
