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

"""Authorization boundaries on a site: two mutually isolated areas, each with its own reader, and
the reads a person or an agent makes across them (floor snapshot, MCP tools, validation status,
reports); plus who may weaken a connector write policy.

bench --site <site> run-tests --app foames --module foames.foames_kernel.test_authorization
"""

from unittest.mock import patch

import frappe
from frappe.permissions import add_user_permission

from foames.foames_kernel import write_gate
from foames.foames_kernel.access import require_read
from foames.foames_mcp import reads
from foames.foames_mes.api import get_floor_snapshot, get_material_status, record_events
from foames.foames_mes.cycle_time_api import get_observed_cycle
from foames.foames_mes.doctype.oee_period.oee_period import get_oee
from foames.foames_mes.doctype.production_schedule.production_schedule import get_machine_schedule
from foames.foames_mes.spc_monitor import get_control_chart
from foames.foames_process_mining import api as process_mining_api
from foames.foames_process_mining.eventlog import Event
from foames.foames_process_mining.extractors import build_event_log
from foames.foames_validation.api import get_qualification_status
from foames.foames_validation.test_validation import make_protocol
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import as_user, extra_hooks, make_machine, make_user

AREA_A = "T-AUTH-A"
AREA_B = "T-AUTH-B"
READER_A = "auth-reader-a@example.com"
READER_B = "auth-reader-b@example.com"
ENGINEER = "auth-engineer@example.com"
POLICY_ADMIN = "auth-policy-admin@example.com"


def process_events_for_authorization(since, until):  # skipcq: PYL-W0613 — hook contract args
	from frappe.utils import get_datetime

	at = get_datetime("2036-02-03 10:00:00")
	return [
		Event("hook-a", "Hook A", at, objects={"machine": [AREA_A]}),
		Event("hook-b", "Hook B", at, objects={"machine": [AREA_B]}),
		Event("hook-mixed", "Hook Mixed", at, objects={"machine": [AREA_A, AREA_B]}),
		Event("hook-unscoped", "Hook Unscoped", at),
	]


def suggestion(machine, title):
	return (
		frappe.get_doc(
			{
				"doctype": "Agent Suggestion",
				"title": title,
				"suggestion": title,
				"agent": "auth-test",
				"category": "Other",
				"reference_doctype": "Machine",
				"reference_name": machine,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


class TestRecordScope(IntegrationTestCase):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self.hidden_a = None
		self.hidden_b = None

	def setUp(self):
		super().setUp()
		for machine in (AREA_A, AREA_B):
			make_machine(machine)
		for user, machine in ((READER_A, AREA_A), (READER_B, AREA_B)):
			make_user(user, "FoaMES Operator", "FoaMES Engineer")
			frappe.db.delete("User Permission", {"user": user})
			add_user_permission("Machine", machine, user)
		self.hidden_a = suggestion(AREA_A, "Check the A press")
		self.hidden_b = suggestion(AREA_B, "Check the B press")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.delete("User Permission", {"user": ("in", [READER_A, READER_B])})
		super().tearDown()

	def test_each_reader_sees_only_their_area_on_the_floor(self):
		for user, mine, other, mine_s, other_s in (
			(READER_A, AREA_A, AREA_B, self.hidden_a, self.hidden_b),
			(READER_B, AREA_B, AREA_A, self.hidden_b, self.hidden_a),
		):
			with as_user(user):
				snapshot = get_floor_snapshot()
			machines = {m["name"] for m in snapshot["machines"]}
			self.assertIn(mine, machines)
			self.assertNotIn(other, machines)
			self.assertEqual(snapshot["scope"]["user"], user)
			self.assertNotIn(other, snapshot["scope"]["machines"])
			suggestions = {s["name"] for s in snapshot["open_suggestions"]}
			self.assertIn(mine_s, suggestions)
			self.assertNotIn(other_s, suggestions)

	def test_a_system_read_still_sees_every_machine(self):
		from foames.foames_mes.floor import floor_snapshot

		machines = {m["name"] for m in floor_snapshot()["machines"]}
		self.assertTrue({AREA_A, AREA_B} <= machines)
		self.assertIsNone(floor_snapshot()["scope"]["machines"])

	def test_an_error_does_not_say_whether_another_area_record_exists(self):
		with as_user(READER_A):
			with self.assertRaises(frappe.PermissionError) as forbidden:
				require_read("Machine", AREA_B)
			with self.assertRaises(frappe.PermissionError) as missing:
				require_read("Machine", "T-AUTH-NOWHERE")
			require_read("Machine", AREA_A)
		self.assertEqual(
			str(forbidden.exception).replace(AREA_B, "X"),
			str(missing.exception).replace("T-AUTH-NOWHERE", "X"),
		)

	def test_mcp_reads_keep_to_the_area(self):
		with as_user(READER_A):
			names = {m["name"] for m in reads.list_machines()}
			self.assertIn(AREA_A, names)
			self.assertNotIn(AREA_B, names)
			with self.assertRaises(frappe.PermissionError):
				reads.get_machine(AREA_B)
			with self.assertRaises(frappe.PermissionError):
				reads.get_suggestion(self.hidden_b)
			self.assertEqual(reads.get_suggestion(self.hidden_a)["name"], self.hidden_a)
			with self.assertRaises(frappe.PermissionError):
				get_material_status(machine=AREA_B)

	def test_active_runs_keep_to_the_runs_a_reader_may_read(self):
		from foames.foames_mes.doctype.work_instruction_run.test_work_instruction_run import make_instruction
		from foames.foames_mes.doctype.work_instruction_run.work_instruction_run import (
			list_active_runs,
			start_run,
		)

		instruction = make_instruction("T-AUTH-WI").name
		mine, other = (start_run(instruction, AREA_A)["name"] for _ in range(2))
		add_user_permission("Work Instruction Run", mine, READER_A)
		with as_user(READER_A):
			self.assertEqual([r.name for r in list_active_runs(AREA_A)], [mine])
			self.assertEqual([r.name for r in list_active_runs()], [mine])
			snapshot = get_floor_snapshot()
			with self.assertRaises(frappe.PermissionError):
				list_active_runs(AREA_B)
		self.assertEqual({r["name"] for r in snapshot["work_instruction_runs"]} & {mine, other}, {mine})

	def test_validation_status_keeps_to_the_area(self):
		make_protocol("IQ", machine=AREA_A, title="IQ of A")
		make_protocol("IQ", machine=AREA_B, title="IQ of B")
		with as_user(READER_A):
			subjects = {row["subject"] for row in get_qualification_status(protocol_type="IQ")}
		self.assertIn(AREA_A, subjects)
		self.assertNotIn(AREA_B, subjects)

	def test_machine_analytics_keep_to_the_area(self):
		since, until = "2026-01-01 08:00:00", "2026-01-01 09:00:00"
		with as_user(READER_A):
			self.assertIn("oee", get_oee(AREA_A, since, until))
			self.assertEqual(
				get_control_chart(AREA_A, "temperature", from_date=since, to_date=until)["readings"],
				0,
			)
			self.assertEqual(get_observed_cycle(AREA_A, since=since, until=until)["machine"], AREA_A)
			for endpoint, args, kwargs in (
				(get_oee, (AREA_B, since, until), {}),
				(
					get_control_chart,
					(AREA_B, "temperature"),
					{"from_date": since, "to_date": until},
				),
				(get_observed_cycle, (AREA_B,), {"since": since, "until": until}),
			):
				with self.assertRaises(frappe.PermissionError):
					endpoint(*args, **kwargs)

	def test_machine_schedule_keeps_to_the_area(self):
		def slots(machines, _since, _until):
			return {machine: [{"start": "2026-01-01 08:00:00"}] for machine in machines}

		with patch(
			"foames.foames_mes.doctype.production_schedule.production_schedule.published_slots",
			side_effect=slots,
		), as_user(READER_A):
			self.assertEqual({row["machine"] for row in get_machine_schedule()}, {AREA_A})
			self.assertEqual({row["machine"] for row in get_machine_schedule(AREA_A)}, {AREA_A})
			with self.assertRaises(frappe.PermissionError):
				get_machine_schedule(AREA_B)

	def test_process_mining_keeps_built_in_events_and_derivations_to_the_area(self):
		for machine in (AREA_A, AREA_B):
			result = record_events(
				[
					{
						"machine": machine,
						"type": "State",
						"state": "Down",
						"timestamp": "2036-02-03T08:00:00",
					},
					{
						"machine": machine,
						"type": "State",
						"state": "Running",
						"timestamp": "2036-02-03T09:00:00",
					},
				]
			)
			self.assertEqual(len(result["accepted"]), 2)

		arguments = {"since": "2036-02-03", "until": "2036-02-04"}
		with as_user(READER_A):
			rows = process_mining_api.events(**arguments, limit=0)
			discovered = process_mining_api.discover(**arguments)
			conformance = process_mining_api.check_conformance(model='["Down", "Running"]', **arguments)
			exported = process_mining_api.export(**arguments)

		machines = {
			machine for row in rows for machine in row.get("objects", {}).get("machine", [])
		}
		self.assertIn(AREA_A, machines)
		self.assertNotIn(AREA_B, machines)
		self.assertEqual(discovered["summary"]["events"], 4)
		self.assertEqual(conformance["cases"], 2)
		self.assertIn(AREA_A, exported)
		self.assertNotIn(AREA_B, exported)

	def test_process_mining_hooks_must_express_an_allowed_machine(self):
		hook = "foames.foames_kernel.test_authorization.process_events_for_authorization"
		with extra_hooks(foames_process_event_extractors=[hook]):
			with as_user(READER_A):
				log = build_event_log(
					"2036-02-03", "2036-02-04", built_in=False, for_user=True
				)
			self.assertEqual(log.case_ids(), ["hook-a"])
			site_wide = build_event_log(
				"2036-02-03", "2036-02-04", built_in=False, for_user=True
			)
		self.assertEqual(
			site_wide.case_ids(), ["hook-a", "hook-b", "hook-mixed", "hook-unscoped"]
		)

	def test_process_mining_source_preview_uses_the_same_machine_contract(self):
		def source(name, object_fields=""):
			return frappe.get_doc(
				{
					"doctype": "Event Log Source",
					"source_name": name,
					"source_doctype": "Machine",
					"case_field": "code",
					"fixed_activity": "Machine",
					"timestamp_field": "creation",
					"object_fields": object_fields,
				}
			).insert()

		scoped = source("T Auth scoped source", "machine=code")
		unscoped = source("T Auth unscoped source")
		with as_user(READER_A):
			preview = scoped.preview()
			unscoped_preview = unscoped.preview()
		self.assertEqual(preview["total"], 1)
		self.assertEqual(preview["events"][0]["objects"], {"machine": [AREA_A]})
		self.assertEqual(unscoped_preview["events"], [])

	def test_process_mining_saved_logs_are_scoped_before_analysis(self):
		saved = frappe.get_doc(
			{
				"doctype": "Process Event Log",
				"title": "T Auth saved log",
				"from_time": "2036-02-03 00:00:00",
				"to_time": "2036-02-04 00:00:00",
				"status": "Extracted",
				"events_json": frappe.as_json(
					[
						{
							"case_id": "saved-a",
							"activity": "Run",
							"timestamp": "2036-02-03T10:00:00",
							"objects": {"machine": [AREA_A]},
						},
						{
							"case_id": "saved-b",
							"activity": "Run",
							"timestamp": "2036-02-03T10:00:00",
							"objects": {"machine": [AREA_B]},
						},
					]
				),
			}
		).insert()
		with as_user(READER_A):
			rows = process_mining_api.events(event_log=saved.name, limit=0)
			discovered = process_mining_api.discover(event_log=saved.name)
			conformance = process_mining_api.check_conformance(
				model='["Run"]', event_log=saved.name
			)
			exported = process_mining_api.export(event_log=saved.name)
		self.assertEqual([row["case_id"] for row in rows], ["saved-a"])
		self.assertEqual(discovered["summary"]["events"], 1)
		self.assertEqual(conformance["cases"], 1)
		self.assertIn(AREA_A, exported)
		self.assertNotIn(AREA_B, exported)


class TestPolicyAuthority(IntegrationTestCase):
	CONNECTOR = "T-AUTH-CONNECTOR"

	def setUp(self):
		super().setUp()
		make_user(ENGINEER, "FoaMES Engineer")
		make_user(POLICY_ADMIN, "FoaMES Engineer", "FoaMES Policy Administrator")
		frappe.db.delete("Connector Write Policy", {"connector": self.CONNECTOR})
		frappe.get_doc(
			{"doctype": "Connector Write Policy", "connector": self.CONNECTOR, "read_only": 1}
		).insert()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.delete("Connector Write Policy", {"connector": self.CONNECTOR})
		super().tearDown()

	def change(self, user, **values):
		with as_user(user):
			doc = frappe.get_doc("Connector Write Policy", self.CONNECTOR)
			doc.update({"approval_reference": "CC-AUTH-1", **values})
			doc.save()

	def test_an_engineer_cannot_lift_the_gate(self):
		for values in ({"read_only": 0}, {"sign_off_role": "FoaMES Operator"}):
			with self.assertRaises(frappe.PermissionError):
				self.change(ENGINEER, **values)
		self.assertTrue(write_gate.is_read_only(self.CONNECTOR))

	def test_an_engineer_cannot_create_a_policy_that_overrides_the_site_gate(self):
		frappe.db.delete("Connector Write Policy", {"connector": self.CONNECTOR})
		for values in ({"when_read_only": "Queue for sign-off"}, {"sign_off_role": "FoaMES Engineer"}):
			with as_user(ENGINEER), self.assertRaises(frappe.PermissionError):
				frappe.get_doc(
					{
						"doctype": "Connector Write Policy",
						"connector": self.CONNECTOR,
						"read_only": 1,
						**values,
					}
				).insert()

	def test_an_engineer_can_tighten(self):
		self.change(ENGINEER, when_read_only="Block")
		self.assertEqual(
			frappe.db.get_value("Connector Write Policy", self.CONNECTOR, "when_read_only"), "Block"
		)

	def test_a_policy_administrator_can_lift_the_gate(self):
		self.change(POLICY_ADMIN, read_only=0)
		self.assertEqual(frappe.db.get_value("Connector Write Policy", self.CONNECTOR, "read_only"), 0)

	def test_an_engineer_cannot_delete_a_read_only_policy(self):
		with as_user(ENGINEER), self.assertRaises(frappe.PermissionError):
			frappe.delete_doc("Connector Write Policy", self.CONNECTOR)
		self.assertTrue(frappe.db.exists("Connector Write Policy", self.CONNECTOR))
