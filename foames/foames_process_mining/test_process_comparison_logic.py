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

"""Independent small-trace arithmetic and censoring/cohort tests. No site is needed."""

import json
import unittest
from datetime import datetime, timedelta, timezone

from foames.foames_mcp.protocol import validate_arguments
from foames.foames_mcp.tools import TOOLS_BY_NAME
from foames.foames_process_mining.comparison import compare_periods, observation_window
from foames.foames_process_mining.eventlog import COMPLETE, START, Event, EventLog

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
T1 = T0 + timedelta(days=1)


def event(case, activity, minute, *, origin=T0, lifecycle=COMPLETE, product="A"):
	attributes = {} if product is None else {"product": product}
	return Event(
		case, activity, origin + timedelta(minutes=minute), lifecycle=lifecycle, attributes=attributes
	)


def case(case_id, minute, duration, *, origin=T0, product="A"):
	return [
		event(case_id, "Cut", minute, origin=origin, lifecycle=START, product=product),
		event(case_id, "Pack", minute + duration, origin=origin, product=product),
	]


def compare(before, after, **options):
	return compare_periods(
		EventLog(before),
		EventLog(after),
		baseline_window=(T0, T0 + timedelta(hours=1)),
		after_window=(T1, T1 + timedelta(hours=2)),
		start_activity="Cut",
		completion_activity="Pack",
		cohort_attribute=options.pop("cohort_attribute", "product"),
		**options,
	)


class TestProcessComparison(unittest.TestCase):
	def test_independent_cycle_arithmetic_and_explicit_rate_denominators(self):
		result = compare(
			case("a", 0, 10) + case("b", 20, 20), case("c", 0, 6, origin=T1) + case("d", 20, 8, origin=T1)
		)
		self.assertEqual(
			result["baseline"]["cycle_time_seconds"],
			{"cases": 2, "mean": 900, "median": 900, "min": 600, "max": 1200},
		)
		self.assertEqual(result["after"]["cycle_time_seconds"]["median"], 420)
		self.assertEqual(result["baseline"]["completed_cases_per_hour"], 2)
		self.assertEqual(result["after"]["completed_cases_per_hour"], 1)
		changes = result["aggregate_changes"]
		self.assertEqual(changes["median_cycle_seconds"]["difference"], -480)
		self.assertAlmostEqual(changes["median_cycle_seconds"]["relative_change"], -8 / 15)
		self.assertEqual(changes["completed_cases_per_hour"]["relative_change"], -0.5)
		self.assertIsNone(result["causal_effect"])
		json.dumps(result, allow_nan=False)

	def test_empty_and_zero_baseline_never_invent_percentages(self):
		result = compare([], case("later", 0, 5, origin=T1))
		self.assertEqual(result["baseline"]["completed_cases_per_hour"], 0)
		self.assertIsNone(result["baseline"]["cycle_time_seconds"]["median"])
		for change in result["aggregate_changes"].values():
			self.assertIsNone(change["difference"])
			self.assertIsNone(change["relative_change"])
		self.assertIsNone(result["stratum_comparisons"][0]["baseline"])

	def test_half_open_completion_window_and_observed_carry_in_start(self):
		before = case("carry-in", -10, 10) + case("edge", 55, 5) + case("old", -30, 5)
		result = compare(before, [])
		period = result["baseline"]
		self.assertEqual(period["completed_case_ids"], ["carry-in"])
		self.assertEqual(period["cycle_time_seconds"]["median"], 600)
		self.assertEqual(period["completed_with_start_before_window"], 1)
		self.assertEqual(period["open_at_end_cases"], ["edge"])
		self.assertEqual(period["observed_cases"], 2)

	def test_future_completion_does_not_close_open_case_at_cutoff(self):
		result = compare(case("unfinished", 50, 20), case("done", 1, 10, origin=T1))
		self.assertEqual(result["baseline"]["open_at_end_cases"], ["unfinished"])
		self.assertEqual(result["baseline"]["completed_cases"], 0)
		self.assertIsNone(result["aggregate_changes"]["median_cycle_seconds"]["difference"])

	def test_open_cases_suppress_cycle_change_even_with_completed_examples(self):
		result = compare(
			[*case("done", 0, 5), event("open", "Cut", 5, lifecycle=START)], case("after", 0, 1, origin=T1)
		)
		change = result["aggregate_changes"]["median_cycle_seconds"]
		self.assertIsNone(change["difference"])
		self.assertIn("baseline_unfinished_cases_at_cutoff", change["withheld_reasons"])
		# Completion throughput remains a measurable completion/window count.
		self.assertEqual(result["aggregate_changes"]["completed_cases_per_hour"]["difference"], -0.5)

	def test_missing_start_contributes_throughput_but_not_cycle_time(self):
		result = compare(
			[event("clipped", "Inspect", 5), event("clipped", "Pack", 10)], case("after", 0, 1, origin=T1)
		)
		period = result["baseline"]
		self.assertEqual(period["completed_cases"], 1)
		self.assertEqual(period["completed_without_start_cases"], ["clipped"])
		self.assertEqual(period["cycle_time_seconds"]["cases"], 0)
		self.assertIsNone(result["aggregate_changes"]["median_cycle_seconds"]["difference"])

	def test_reversed_boundary_is_visible_and_excluded_from_cycle(self):
		result = compare([event("bad", "Pack", 1), event("bad", "Cut", 2, lifecycle=START)], [])
		self.assertEqual(result["baseline"]["invalid_boundary_order_cases"], ["bad"])
		self.assertEqual(result["baseline"]["cycle_time_seconds"]["cases"], 0)

	def test_changed_product_mix_withholds_aggregate_but_compares_same_products(self):
		before = case("a1", 0, 5) + case("a2", 10, 5) + case("b1", 20, 20, product="B")
		after = case("a3", 0, 4, origin=T1) + case("b2", 10, 18, origin=T1, product="B")
		result = compare(before, after)
		self.assertFalse(result["cohort_mix_equal"])
		for change in result["aggregate_changes"].values():
			self.assertIsNone(change["difference"])
			self.assertIn("completed_cohort_mix_differs", change["withheld_reasons"])
		by_product = {row["value"]: row for row in result["stratum_comparisons"]}
		self.assertEqual(by_product["A"]["changes"]["median_cycle_seconds"]["difference"], -60)
		self.assertEqual(by_product["B"]["changes"]["median_cycle_seconds"]["difference"], -120)

	def test_missing_conflicting_invalid_and_undeclared_cohorts_stay_distinct(self):
		before = case("missing", 0, 1, product=None)
		before += [event("conflict", "Cut", 5, lifecycle=START), event("conflict", "Pack", 6, product="B")]
		before += case("invalid", 10, 1, product=12)
		result = compare(before, case("after", 0, 1, origin=T1))
		self.assertEqual(
			{row["status"] for row in result["baseline"]["strata"]}, {"missing", "conflicting", "invalid"}
		)
		self.assertIsNone(result["cohort_mix_equal"])
		self.assertIsNone(result["aggregate_changes"]["completed_cases_per_hour"]["difference"])
		undeclared = compare(case("x", 0, 1), case("y", 0, 1, origin=T1), cohort_attribute=None)
		self.assertIn(
			"cohort_attribute_not_declared",
			undeclared["aggregate_changes"]["median_cycle_seconds"]["withheld_reasons"],
		)

	def test_late_product_attribute_cannot_relabel_completed_case(self):
		before = [*case("missing", 0, 1, product=None), event("missing", "Other", 50, product="B")]
		result = compare(before, [])
		self.assertEqual(result["baseline"]["strata"][0]["status"], "missing")
		self.assertEqual(
			result["baseline"]["data_quality"]["events_after_first_completion_cases"], ["missing"]
		)

	def test_repeated_terminal_does_not_double_count_case_completion(self):
		before = [*case("a", 0, 1), event("a", "Pack", 2)]
		result = compare(before, case("b", 0, 1, origin=T1))
		self.assertEqual(result["baseline"]["completed_cases"], 1)
		self.assertEqual(result["baseline"]["data_quality"]["repeated_completion_cases"], ["a"])
		self.assertIn(
			"baseline_ambiguous_or_repeated_events",
			result["aggregate_changes"]["completed_cases_per_hour"]["withheld_reasons"],
		)
		self.assertIsNone(result["stratum_comparisons"][0]["changes"]["median_cycle_seconds"]["difference"])

	def test_same_completed_case_cannot_support_two_periods(self):
		result = compare(case("same", 0, 10), case("same", 0, 5, origin=T1))
		for change in result["aggregate_changes"].values():
			self.assertIsNone(change["difference"])
			self.assertIn("completed_cases_overlap_between_periods", change["withheld_reasons"])

	def test_identical_activity_timestamp_rows_are_visible_and_suppress_changes(self):
		before = case("a", 0, 1)
		before.append(before[-1])
		result = compare(before, case("b", 0, 1, origin=T1))
		self.assertEqual(result["baseline"]["data_quality"]["exact_activity_timestamp_duplicates"], 1)
		self.assertEqual(result["baseline"]["ambiguous_event_cases"], ["a"])
		self.assertIsNone(result["aggregate_changes"]["median_cycle_seconds"]["difference"])

	def test_waits_require_recorded_starts_and_rework_counts_cases(self):
		before = [
			event("a", "Cut", 0, lifecycle=START),
			event("a", "Cut", 2),
			event("a", "Inspect", 7, lifecycle=START),
			event("a", "Inspect", 8),
			event("a", "Inspect", 10, lifecycle=START),
			event("a", "Inspect", 11),
			event("a", "Pack", 12, lifecycle=START),
			event("a", "Pack", 13),
		]
		result = compare(before, [])
		self.assertEqual(result["baseline"]["rework_cases"], {"Inspect": 1})
		self.assertEqual(result["baseline"]["rework_case_rates"], {"Inspect": 1})
		self.assertEqual(
			result["baseline"]["bottlenecks"][0],
			{
				"activity": "Inspect",
				"observations": 2,
				"total_waiting_seconds": 420,
				"mean_waiting_seconds": 210,
				"median_waiting_seconds": 210,
			},
		)
		complete_only = compare([event("b", "Cut", 0), event("b", "Pack", 5)], [], start_lifecycle=COMPLETE)
		self.assertEqual(complete_only["baseline"]["bottlenecks"], [])

	def test_same_activity_start_complete_pair_and_unsorted_input(self):
		before = [event("a", "Cycle", 5), event("a", "Cycle", 0, lifecycle=START)]
		result = compare_periods(
			EventLog(before),
			EventLog([]),
			baseline_window=(T0, T0 + timedelta(hours=1)),
			after_window=(T1, T1 + timedelta(hours=1)),
			start_activity="Cycle",
			completion_activity="Cycle",
		)
		self.assertEqual(result["baseline"]["cycle_time_seconds"]["median"], 300)

	def test_invalid_windows_boundaries_and_mixed_timezone_inputs(self):
		self.assertEqual(
			observation_window("2026-01-01T01:00:00+01:00", "2026-01-01T02:00:00+01:00"),
			(T0, T0 + timedelta(hours=1)),
		)
		self.assertEqual(observation_window(T0.replace(tzinfo=None), T0 + timedelta(hours=1))[0], T0)
		for window in ((T0, T0), (T1, T0), (None, T0), ("bad", T1)):
			with self.subTest(window=window), self.assertRaises(ValueError):
				observation_window(*window)
		with self.assertRaises(ValueError):
			compare_periods(
				EventLog(),
				EventLog(),
				baseline_window=(T0, T1),
				after_window=(T0, T1),
				start_activity="Cut",
				completion_activity="Pack",
			)
		with self.assertRaises(ValueError):
			compare([], [], start_lifecycle="other")

	def test_read_only_mcp_contract_requires_saved_logs_and_explicit_windows(self):
		tool = TOOLS_BY_NAME["foames_mining_compare_periods"]
		self.assertTrue(tool.read_only)
		self.assertEqual(tool.method, "foames.foames_process_mining.api.compare_periods")
		args = {
			"baseline_event_log": "Before",
			"after_event_log": "After",
			"baseline_since": T0.isoformat(),
			"baseline_until": (T0 + timedelta(hours=1)).isoformat(),
			"after_since": T1.isoformat(),
			"after_until": (T1 + timedelta(hours=1)).isoformat(),
			"start_activity": "Cut",
			"completion_activity": "Pack",
		}
		validate_arguments(tool.input_schema, args)
		self.assertIn("after_event_log", tool.input_schema["required"])


if __name__ == "__main__":
	unittest.main()
