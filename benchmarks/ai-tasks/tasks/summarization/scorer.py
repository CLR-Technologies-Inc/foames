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

"""Fact coverage over five key facts; unsupported numeric and machine claims per summary."""

from foames_ai_tasks import shiftlog as L
from foames_ai_tasks.taskkit import example, item, mean

METRICS = {
	"fact_coverage": {
		"higher_is_better": True,
		"description": "Share of the five key facts the summary states, averaged over shifts.",
	},
	"unsupported_claims": {
		"higher_is_better": False,
		"description": "Numbers and machine ids per summary that the log does not support.",
	},
}
FACTS = ("total_minutes", "stops", "top_reason", "top_machine", "longest_minutes")


def covered(text, facts):
	return {
		"total_minutes": L.mentions_number(text, facts["total_minutes"]),
		"stops": L.mentions_number(text, facts["stops"]),
		"top_reason": L.mentions_phrase(text, facts["top_reason"]),
		"top_machine": L.mentions_machine(text, facts["top_machine"]),
		"longest_minutes": L.mentions_number(text, facts["longest_minutes"]),
	}


def allowed(item):
	ref = item.reference
	nums = {float(e["minutes"]) for e in item.input["events"]}
	for e in item.input["events"]:
		h, m = e["start"].split(":")
		nums |= {float(h), float(m)}
	nums |= {float(v) for v in ref["facts"].values() if isinstance(v, (int, float))}
	nums |= {float(v) for v in ref["by_machine"].values()} | {float(v) for v in ref["by_reason"].values()}
	machines = {e["machine"] for e in item.input["events"]}
	return nums, machines


def item_stats(pred, item, ctx):
	if pred is None:
		return {"coverage": 0.0, "unsupported": 0}
	text = pred["summary"]
	got = covered(text, item.reference["facts"])
	nums, machines = allowed(item)
	return {
		"coverage": sum(got.values()) / len(FACTS),
		"unsupported": L.unsupported_claims(text, nums, machines),
	}


def aggregate(stats, items, ctx):
	return {
		"fact_coverage": mean([s["coverage"] for s in stats]),
		"unsupported_claims": mean([s["unsupported"] for s in stats]),
	}


def oracle(item, out_dir, ctx):
	return {"summary": item.reference["summary"]}


def examples(ctx):
	events = [
		{"start": "06:30", "machine": "CNC-01", "reason": "jam", "minutes": 10},
		{"start": "07:10", "machine": "CNC-02", "reason": "jam", "minutes": 25},
		{"start": "08:00", "machine": "CNC-01", "reason": "tool change", "minutes": 5},
	]
	facts = {
		"total_minutes": 40,
		"stops": 3,
		"top_reason": "jam",
		"top_reason_minutes": 35,
		"top_machine": "CNC-02",
		"top_machine_minutes": 25,
		"longest_minutes": 25,
		"longest_machine": "CNC-02",
	}
	it = item(
		"x1",
		{"shift": "s", "events": events},
		{
			"facts": facts,
			"by_machine": {"CNC-01": 15, "CNC-02": 25},
			"by_reason": {"jam": 35, "tool change": 5},
			"summary": "",
		},
	)
	good = "Three stops cost 40 minutes. Jams caused most of it; CNC-02 lost 25 minutes in the longest stop."
	# Covers total, stops (as a word), top reason, top machine and longest stop; no invented specifics.
	bad = "Downtime was 55 minutes, mostly jams on CNC-07."
	# Covers only the top reason; 55 and CNC-07 are unsupported.
	return [
		example(
			"complete and supported",
			"correct",
			[it],
			[{"summary": good}],
			{"fact_coverage": 1.0, "unsupported_claims": 0.0},
		),
		example(
			"invented total and machine",
			"incorrect",
			[it],
			[{"summary": bad}],
			{"fact_coverage": 0.2, "unsupported_claims": 2.0},
		),
		example(
			"summary as a list", "malformed", [it], [{"summary": ["40 minutes"]}], {"fact_coverage": 0.0}
		),
	]
