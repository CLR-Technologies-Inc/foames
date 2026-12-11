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


"""Unit keys, unit resolution, gateway log parsing and the unit ledger. No Frappe site needed."""

import unittest
from datetime import datetime

from foames.foames_mes.spc import imr_chart
from foames.foames_unit_trace.units import (
	UnitError,
	ai_call_from_gateway,
	judge_measurements,
	normalise_type,
	parse_unit_key,
	resolve_unit,
	summarise_calls,
	to_datetime,
	trace_url,
	unit_from_mapping,
	unit_key,
	unit_ledger,
	unit_tag,
	units_on_machine,
)

T0 = datetime(2026, 12, 4, 8, 0, 0)


def gateway_entry(**extra):
	entry = {
		"id": "chatcmpl-1",
		"call_type": "acompletion",
		"model": "small-model",
		"model_group": "small",
		"status": "success",
		"prompt_tokens": 120,
		"completion_tokens": 30,
		"total_tokens": 150,
		"response_cost": 0.00042,
		"startTime": 1796371200.0,
		"endTime": 1796371201.25,
		"trace_id": "trace-1",
		"request_tags": [],
		"messages": [{"role": "user", "content": "Is SN-0042 within tolerance?"}],
		"response": {"choices": [{"message": {"content": "Yes."}}]},
		"metadata": {
			"user_api_key_alias": "line-2-agent",
			"user_api_key_team_alias": "quality",
			"requester_metadata": {},
		},
	}
	entry.update(extra)
	return entry


class TestUnitKeys(unittest.TestCase):
	def test_key_round_trip_keeps_id_case_and_colons(self):
		self.assertEqual(unit_key("Serial", "SN-0042"), "serial:SN-0042")
		self.assertEqual(unit_key("work order", "WO:7"), "work-order:WO:7")
		self.assertEqual(parse_unit_key("work-order:WO:7"), ("Work Order", "WO:7"))
		self.assertEqual(parse_unit_key(unit_tag("Lot", "L-9")), ("Lot", "L-9"))

	def test_bad_references_are_reported(self):
		for bad in ("SN-1", "pallet:P-1", "serial:", "serial:  "):
			with self.assertRaises(UnitError, msg=bad):
				parse_unit_key(bad)
		with self.assertRaises(UnitError):
			unit_key("Serial", "x" * 141)
		with self.assertRaises(UnitError):
			unit_key("Serial", "a\nb")
		with self.assertRaises(UnitError):
			normalise_type("Widget")
		with self.assertRaises(UnitError):
			unit_from_mapping({"foames_unit": 42})

	def test_unit_from_mapping_forms(self):
		self.assertEqual(unit_from_mapping({"foames_unit": "batch:B-17"}), ("Batch", "B-17"))
		self.assertEqual(
			unit_from_mapping({"foames_unit": {"type": "Serial", "id": "SN-1"}}), ("Serial", "SN-1")
		)
		# On a measurement, "unit" is the engineering unit, never the produced unit.
		self.assertIsNone(unit_from_mapping({"unit": "degC", "unit_type": "x"}))
		self.assertEqual(
			unit_from_mapping({"foames_unit_type": "lot", "foames_unit_id": "L-1"}), ("Lot", "L-1")
		)
		self.assertEqual(unit_from_mapping({"tags": ["prod", "foames-unit:serial:SN-2"]}), ("Serial", "SN-2"))
		self.assertIsNone(unit_from_mapping({"tags": ["prod"]}))
		self.assertIsNone(unit_from_mapping(None))
		with self.assertRaises(UnitError):
			unit_from_mapping({"foames_unit_type": "Serial"})


VISITS = (
	{
		"machine": "M1",
		"unit_type": "Serial",
		"unit_id": "SN-1",
		"started_on": "2026-12-04 08:00:00",
		"ended_on": "2026-12-04 08:10:00",
	},
	{
		"machine": "M1",
		"unit_type": "Serial",
		"unit_id": "SN-2",
		"started_on": "2026-12-04 08:10:00",
		"ended_on": None,
	},
	{
		"machine": "OVEN",
		"unit_type": "Lot",
		"unit_id": "L-1",
		"started_on": "2026-12-04 07:00:00",
		"ended_on": None,
	},
	{
		"machine": "OVEN",
		"unit_type": "Lot",
		"unit_id": "L-2",
		"started_on": "2026-12-04 07:30:00",
		"ended_on": None,
	},
)


class TestResolution(unittest.TestCase):
	visits = VISITS

	def test_visit_end_is_exclusive(self):
		self.assertEqual(units_on_machine(self.visits, "M1", "2026-12-04 08:09:59"), [("Serial", "SN-1")])
		self.assertEqual(units_on_machine(self.visits, "M1", "2026-12-04 08:10:00"), [("Serial", "SN-2")])
		self.assertEqual(units_on_machine(self.visits, "M1", "2026-12-04 07:59:59"), [])
		self.assertEqual(units_on_machine(self.visits, "M2", "2026-12-04 08:05:00"), [])

	def test_precedence_and_ambiguity(self):
		self.assertEqual(
			resolve_unit(("Serial", "A"), ("Serial", "B"), [("Serial", "C")]), ("Serial", "A", "Explicit")
		)
		self.assertEqual(resolve_unit(None, ("Serial", "B"), [("Serial", "C")]), ("Serial", "B", "Session"))
		self.assertEqual(resolve_unit(None, None, [("Serial", "C")]), ("Serial", "C", "Machine Visit"))
		oven = units_on_machine(self.visits, "OVEN", "2026-12-04 08:00:00")
		self.assertEqual(resolve_unit(None, None, oven), (None, None, "Ambiguous"))
		self.assertEqual(resolve_unit(), (None, None, "Unresolved"))

	def test_times(self):
		self.assertEqual(to_datetime("2026-12-04T08:00:00Z"), T0)
		self.assertEqual(to_datetime("2026-12-04T03:00:00-05:00"), T0)
		self.assertIsNone(to_datetime("not a time"))
		self.assertIsNone(to_datetime(float("nan")))
		self.assertIsNone(to_datetime(1e100))  # out of range: no time, not an error
		from zoneinfo import ZoneInfo

		eastern = ZoneInfo("America/New_York")
		self.assertEqual(to_datetime("2026-12-04T13:00:00Z", eastern), T0)
		self.assertEqual(to_datetime(T0.replace(tzinfo=None), eastern), T0)  # naive: already local
		pacific = ZoneInfo("America/Los_Angeles")
		call = ai_call_from_gateway(
			gateway_entry(startTime="2020-11-01T08:59:59Z", endTime="2020-11-01T09:00:01Z"), tz=pacific
		)
		self.assertEqual(call["latency_ms"], 2000.0)  # across the clocks going back


class TestGatewayPayload(unittest.TestCase):
	def test_counts_cost_timing_without_text_by_default(self):
		call = ai_call_from_gateway(gateway_entry())
		self.assertEqual(call["call_id"], "chatcmpl-1")
		self.assertEqual(call["status"], "Succeeded")
		self.assertEqual(
			(call["prompt_tokens"], call["completion_tokens"], call["total_tokens"]), (120, 30, 150)
		)
		self.assertAlmostEqual(call["cost"], 0.00042)
		self.assertEqual(call["latency_ms"], 1250.0)
		self.assertEqual((call["key_alias"], call["team"]), ("line-2-agent", "quality"))
		self.assertIsNone(call["explicit_unit"])
		self.assertNotIn("prompt_text", call)

	def test_text_only_when_asked(self):
		call = ai_call_from_gateway(gateway_entry(), store_text=True)
		self.assertIn("SN-0042", call["prompt_text"])
		self.assertIn("Yes.", call["response_text"])

	def test_unit_machine_and_run_from_requester_metadata(self):
		entry = gateway_entry(
			metadata={
				"requester_metadata": {
					"foames_unit": "serial:SN-0042",
					"foames_machine": "CNC-01",
					"hatchet_run_id": "run-9",
					"purpose": "first-article check",
				}
			}
		)
		call = ai_call_from_gateway(entry)
		self.assertEqual(call["explicit_unit"], ("Serial", "SN-0042"))
		self.assertEqual(
			(call["machine_source"], call["workflow_run_id"], call["purpose"]),
			("CNC-01", "run-9", "first-article check"),
		)

	def test_unit_from_tag_and_requester_wins_over_spend_metadata(self):
		call = ai_call_from_gateway(gateway_entry(request_tags=["foames-unit:batch:B-1"]))
		self.assertEqual(call["explicit_unit"], ("Batch", "B-1"))
		entry = gateway_entry(
			metadata={
				"spend_logs_metadata": {"foames_unit": "lot:L-1"},
				"requester_metadata": {"foames_unit": "lot:L-2"},
			}
		)
		self.assertEqual(ai_call_from_gateway(entry)["explicit_unit"], ("Lot", "L-2"))

	def test_failure_missing_totals_and_bad_input(self):
		call = ai_call_from_gateway(
			gateway_entry(status="failure", total_tokens=0, error_str="rate limited", response_cost=None)
		)
		self.assertEqual((call["status"], call["total_tokens"], call["cost"]), ("Failed", 150, 0.0))
		self.assertEqual(call["error"], "rate limited")
		with self.assertRaises(ValueError):
			ai_call_from_gateway({"model": "x"})
		with self.assertRaises(UnitError):
			ai_call_from_gateway(gateway_entry(metadata={"requester_metadata": {"foames_unit": "SN-1"}}))

	def test_trace_url(self):
		self.assertEqual(
			trace_url("https://lf.example/project/p/traces/{trace_id}", "a b"),
			"https://lf.example/project/p/traces/a%20b",
		)
		self.assertIsNone(trace_url("https://lf.example/", "x"))
		self.assertIsNone(trace_url(None, "x"))
		# Too long for the field: left out, so the call is still recorded.
		self.assertIsNone(trace_url("https://lf.example/" + "p" * 990 + "/{trace_id}", "abcdef"))


class TestLedger(unittest.TestCase):
	def test_call_totals(self):
		calls = [
			{
				"model": "a",
				"total_tokens": 100,
				"prompt_tokens": 80,
				"completion_tokens": 20,
				"cost": 0.01,
				"latency_ms": 200,
				"status": "Succeeded",
			},
			{
				"model": "a",
				"total_tokens": 50,
				"prompt_tokens": 40,
				"completion_tokens": 10,
				"cost": 0.005,
				"latency_ms": 400,
				"status": "Failed",
			},
			{
				"model": "b",
				"total_tokens": 10,
				"prompt_tokens": 5,
				"completion_tokens": 5,
				"cost": 0.1,
				"latency_ms": None,
				"status": "Succeeded",
			},
		]
		summary = summarise_calls(calls)
		self.assertEqual((summary["calls"], summary["failed"], summary["total_tokens"]), (3, 1, 160))
		self.assertAlmostEqual(summary["cost"], 0.115)
		self.assertEqual(summary["median_latency_ms"], 300)
		self.assertEqual([r["model"] for r in summary["by_model"]], ["b", "a"])
		self.assertEqual(summarise_calls([])["median_latency_ms"], None)

	def test_measurements_against_machine_control_limits_and_spec(self):
		history = [10.0, 10.2, 9.9, 10.1, 10.0, 9.8, 10.2, 10.1, 9.9, 10.0]
		chart = imr_chart(history)["individuals"]
		limits = {("CNC-01", "diameter"): {"cl": chart["cl"], "ucl": chart["ucl"], "lcl": chart["lcl"]}}
		readings = [
			{"machine": "CNC-01", "measurement_name": "diameter", "value": 10.05},
			{
				"machine": "CNC-01",
				"measurement_name": "diameter",
				"value": chart["ucl"],
			},  # on the limit: inside
			{"machine": "CNC-01", "measurement_name": "diameter", "value": 11.0},
			{"machine": "CNC-01", "measurement_name": "surface", "value": "bad"},
			{"machine": "OVEN", "measurement_name": "temp", "value": 180},
		]
		rows = judge_measurements(readings, limits, {"diameter": {"lsl": 9.5, "usl": 10.9}})
		self.assertEqual(
			[(r["machine"], r["measurement"]) for r in rows], [("CNC-01", "diameter"), ("OVEN", "temp")]
		)
		diameter, temp = rows
		self.assertEqual((diameter["n"], diameter["out_of_control"], diameter["out_of_spec"]), (3, 1, 1))
		self.assertEqual(diameter["verdict"], "Out of spec")
		self.assertEqual(temp["verdict"], "No limits")

	def test_out_of_control_but_in_spec(self):
		rows = judge_measurements(
			[{"machine": "M", "measurement_name": "x", "value": 5}],
			{("M", "x"): {"cl": 1, "ucl": 2, "lcl": 0}},
			{"x": {"lsl": 0, "usl": 10}},
		)
		self.assertEqual(rows[0]["verdict"], "Out of control")

	def test_ledger_totals(self):
		ledger = unit_ledger(
			[{"model": "a", "total_tokens": 5, "cost": 0.5}],
			[{"machine": "M", "measurement_name": "x", "value": 5}],
			{("M", "x"): {"cl": 1, "ucl": 2, "lcl": 0}},
		)
		self.assertEqual((ledger["ai"]["calls"], ledger["readings"], ledger["out_of_control"]), (1, 1, 1))


if __name__ == "__main__":
	unittest.main()
