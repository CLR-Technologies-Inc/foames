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

import json

import frappe
from frappe.permissions import add_user_permission

from foames.foames_mes.api import post_suggestion
from foames.foames_mes.doctype.agent_suggestion.agent_suggestion import raise_suggestions
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import as_user, make_machine, make_user


def finding(rule_key="t-sug:one", **overrides):
	values = {
		"rule_key": rule_key,
		"category": "Other",
		"severity": "Info",
		"title": "Something to look at",
		"suggestion": "Look at it.",
		"evidence": {"seen": 1},
	}
	values.update(overrides)
	return values


class TestAgentSuggestion(IntegrationTestCase):
	@staticmethod
	def make(**overrides):
		values = {"doctype": "Agent Suggestion", "title": "T", "category": "Other", "suggestion": "S"}
		values.update(overrides)
		return frappe.get_doc(values).insert()

	def test_defaults(self):
		doc = self.make()
		self.assertEqual((doc.status, doc.severity), ("Open", "Warning"))
		self.assertIsNone(doc.resolved_on)
		self.assertTrue(doc.name.startswith("SUG-"))

	def test_rule_key_default_shapes(self):
		named = self.make(agent="plant-agent")
		self.assertTrue(named.rule_key.startswith("plant-agent:"))
		manual = self.make()
		self.assertTrue(manual.rule_key.startswith("manual:"))
		self.assertNotEqual(named.rule_key, manual.rule_key)
		self.assertEqual(self.make(rule_key="given").rule_key, "given")

	def test_resolving_records_who_and_when(self):
		for status in ("Accepted", "Dismissed", "Done"):
			doc = self.make()
			doc.status = status
			doc.save()
			self.assertTrue(doc.resolved_on, status)
			self.assertEqual(doc.resolved_by, "Administrator")

	def test_reopening_clears_the_resolution_time(self):
		doc = self.make()
		doc.status = "Done"
		doc.save()
		doc.status = "Open"
		doc.save()
		self.assertIsNone(doc.resolved_on)
		self.assertIsNone(doc.resolved_by)

	def test_reference_must_exist(self):
		make_machine("T-SUG-REF")
		doc = self.make(reference_doctype="Machine", reference_name="T-SUG-REF")
		self.assertEqual(doc.reference_name, "T-SUG-REF")
		with self.assertRaises(frappe.ValidationError):
			self.make(reference_doctype="Machine", reference_name="T-SUG-NO-SUCH-MACHINE")


class TestRaiseSuggestions(IntegrationTestCase):
	def test_creates_once_per_open_rule_key(self):
		[name] = raise_suggestions(
			[finding()]
		)  # skipcq: PYL-W0632 -- test asserts exactly one result; ValueError is the intended failure
		self.assertEqual(raise_suggestions([finding()]), [])
		doc = frappe.get_doc("Agent Suggestion", name)
		self.assertEqual((doc.agent, doc.status, doc.rule_key), ("foames-rules", "Open", "t-sug:one"))
		self.assertEqual(json.loads(doc.evidence), {"seen": 1})

	def test_resolved_suggestion_is_reopened_with_new_evidence(self):
		[name] = raise_suggestions(
			[finding()]
		)  # skipcq: PYL-W0632 -- test asserts exactly one result; ValueError is the intended failure
		doc = frappe.get_doc("Agent Suggestion", name)
		doc.status = "Dismissed"
		doc.resolution = "Not relevant"
		doc.save()
		self.assertEqual(raise_suggestions([finding(evidence={"seen": 2}, suggestion="Again.")]), [name])
		doc.reload()
		self.assertEqual((doc.status, doc.resolution, doc.suggestion), ("Open", None, "Again."))
		self.assertEqual(json.loads(doc.evidence), {"seen": 2})
		self.assertIsNone(doc.resolved_on)

	def test_several_findings_and_a_custom_agent(self):
		created = raise_suggestions([finding("t-sug:a"), finding("t-sug:b")], agent="my-agent")
		self.assertEqual(len(created), 2)
		agents = frappe.get_all("Agent Suggestion", {"name": ("in", created)}, pluck="agent")
		self.assertEqual(set(agents), {"my-agent"})

	def test_list_evidence_is_stored_as_json(self):
		[name] = raise_suggestions(
			[finding("t-sug:list", evidence=[1, 2, 3])]
		)  # skipcq: PYL-W0632 -- test asserts exactly one result; ValueError is the intended failure
		self.assertEqual(json.loads(frappe.db.get_value("Agent Suggestion", name, "evidence")), [1, 2, 3])


class TestPostSuggestion(IntegrationTestCase):
	@staticmethod
	def scoped_operator():
		suffix = frappe.generate_hash(length=8).upper()
		allowed = make_machine(f"T-SUG-ALLOWED-{suffix}").name
		denied = make_machine(f"T-SUG-DENIED-{suffix}").name
		user = f"foames-sug-{suffix.lower()}@example.com"
		make_user(user, "FoaMES Operator")
		add_user_permission("Machine", allowed, user)
		return user, allowed, denied

	def test_evidence_may_arrive_as_a_json_string(self):
		name = post_suggestion(
			"Chiller", "Downtime", "Check it.", agent="ext", evidence='{"trips": 3}', rule_key="ext:chiller:1"
		)
		doc = frappe.get_doc("Agent Suggestion", name)
		self.assertEqual(json.loads(doc.evidence), {"trips": 3})
		self.assertEqual((doc.agent, doc.severity), ("ext", "Warning"))

	def test_without_a_rule_key_every_post_is_new(self):
		first = post_suggestion("A", "Other", "x", agent="ext")
		second = post_suggestion("A", "Other", "x", agent="ext")
		self.assertNotEqual(first, second)
		self.assertTrue(frappe.db.get_value("Agent Suggestion", first, "rule_key").startswith("ext:"))

	def test_repeated_rule_key_returns_the_open_suggestion(self):
		first = post_suggestion("A", "Other", "x", agent="ext", rule_key="ext:same")
		self.assertEqual(post_suggestion("A", "Other", "y", agent="ext", rule_key="ext:same"), first)
		self.assertEqual(frappe.db.get_value("Agent Suggestion", first, "suggestion"), "x")

	def test_needs_create_permission(self):
		make_user("foames-sug-quality@example.com", "FoaMES Quality")
		make_user("foames-sug-operator@example.com", "FoaMES Operator")
		with as_user("foames-sug-quality@example.com"), self.assertRaises(frappe.PermissionError):
			post_suggestion("A", "Other", "x", agent="ext")
		with as_user("foames-sug-operator@example.com"):
			name = post_suggestion("A", "Other", "x", agent="ext")
		self.assertEqual(
			frappe.db.get_value("Agent Suggestion", name, "owner"), "foames-sug-operator@example.com"
		)

	def test_reference_requires_a_linkable_document_type_and_name(self):
		with self.assertRaises(frappe.ValidationError):
			post_suggestion(
				"A", "Other", "x", agent="ext", reference_doctype="Machine", rule_key="ext:half-reference"
			)
		with self.assertRaises(frappe.ValidationError):
			post_suggestion(
				"A",
				"Other",
				"x",
				agent="ext",
				reference_doctype="No Such DocType",
				reference_name="anything",
				rule_key="ext:bad-doctype",
			)
		with self.assertRaises(frappe.ValidationError):
			post_suggestion(
				"A",
				"Other",
				"x",
				agent="ext",
				reference_doctype="Shift Pattern Shift",
				reference_name="anything",
				rule_key="ext:child-doctype",
			)

	def test_restricted_operator_can_post_only_to_an_allowed_machine(self):
		user, allowed, denied = self.scoped_operator()
		denied_key = f"ext:denied:{denied}"
		allowed_key = f"ext:allowed:{allowed}"
		with as_user(user):
			with self.assertRaises(frappe.PermissionError):
				post_suggestion(
					"Denied machine",
					"Other",
					"x",
					agent="ext",
					reference_doctype="Machine",
					reference_name=denied,
					rule_key=denied_key,
				)
			name = post_suggestion(
				"Allowed machine",
				"Other",
				"x",
				agent="ext",
				reference_doctype="Machine",
				reference_name=allowed,
				rule_key=allowed_key,
			)
			self.assertEqual(
				post_suggestion(
					"Allowed machine",
					"Other",
					"ignored duplicate",
					agent="ext",
					reference_doctype="Machine",
					reference_name=allowed,
					rule_key=allowed_key,
				),
				name,
			)
		self.assertFalse(frappe.db.exists("Agent Suggestion", {"rule_key": denied_key}))
		doc = frappe.get_doc("Agent Suggestion", name)
		self.assertEqual((doc.reference_name, doc.suggestion), (allowed, "x"))
		doc.status = "Done"
		doc.save()
		with as_user(user):
			self.assertEqual(
				post_suggestion(
					"Allowed machine",
					"Other",
					"authorized update",
					agent="ext",
					reference_doctype="Machine",
					reference_name=allowed,
					rule_key=allowed_key,
				),
				name,
			)
		doc.reload()
		self.assertEqual(
			(doc.status, doc.suggestion, doc.reference_name), ("Open", "authorized update", allowed)
		)

	def test_cross_area_rule_key_cannot_disclose_or_reopen_a_suggestion(self):
		user, allowed, denied = self.scoped_operator()
		for status in ("Open", "Done"):
			key = f"ext:hidden:{status.lower()}:{denied}"
			hidden = frappe.get_doc(
				{
					"doctype": "Agent Suggestion",
					"title": "Hidden",
					"category": "Other",
					"suggestion": "Original",
					"agent": "other-agent",
					"rule_key": key,
					"status": status,
					"reference_doctype": "Machine",
					"reference_name": denied,
				}
			).insert(ignore_permissions=True)
			with as_user(user), self.assertRaises(frappe.PermissionError) as denied_error:
				post_suggestion(
					"Replacement",
					"Other",
					"Changed",
					agent="ext",
					reference_doctype="Machine",
					reference_name=allowed,
					rule_key=key,
				)
			self.assertNotIn(hidden.name, str(denied_error.exception))
			self.assertNotIn(denied, str(denied_error.exception))
			hidden.reload()
			self.assertEqual(
				(hidden.status, hidden.suggestion, hidden.reference_name), (status, "Original", denied)
			)
