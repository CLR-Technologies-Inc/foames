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

"""Fictional bag-filling route plans; never production, telemetry or approvals."""

from copy import deepcopy

LINE_ASSET = "DEMO-ASSET-PACKAGING"
MANUAL_ASSET = "DEMO-ASSET-MANUAL-FILLING"
LINE_INSTRUCTION = "DEMO-WI-FILLING-LINE"
MANUAL_INSTRUCTION = "DEMO-WI-FILLING-MANUAL"


def _route(manual):
	return {
		"id": "manual" if manual else "line",
		"label": "Manual operator filling" if manual else "Automated filling line",
		"asset_id": MANUAL_ASSET if manual else LINE_ASSET,
		"instruction_id": MANUAL_INSTRUCTION if manual else LINE_INSTRUCTION,
		"summary": (
			"A proposed operator fallback for an authorized, separately identified quantity. No manual output is recorded."
			if manual
			else "Line-assisted weighing, filling and sealing with human material release and quality review."
		),
		"steps": [
			{
				"id": "release",
				"title": "Identify released material",
				"action": "A person checks roast-lot release, package materials and the assigned quantity before either route begins. A quality hold blocks both routes.",
				"evidence": "Lot and packaging-material IDs, release reference, operator, timestamp and assigned quantity.",
				"shared": True,
			},
			{
				"id": "prepare",
				"title": "Prepare and tare",
				"action": (
					"Review the changeover authorization and local isolation/hygiene procedure. Check the manual scale and tare the empty bag."
					if manual
					else "An operator reviews line clearance, scale checks, tare and the approved setup before line-assisted work."
				),
				"evidence": "Readiness and scale-check records, tare, route reason, changeover time and lot-split boundary; none are supplied here.",
				"shared": False,
			},
			{
				"id": "dose",
				"title": "Weigh the dose",
				"action": (
					"An operator weighs each assigned dose using the reviewed scale and local fill specification."
					if manual
					else "The line's dosing/weighing station meters the assigned coffee under its reviewed fill specification."
				),
				"evidence": "Net fill mass, unit, container/sample identity and timestamp. The replay's 250 g bag is an assumption, not an approved limit.",
				"shared": False,
			},
			{
				"id": "fill",
				"title": "Fill the bag",
				"action": (
					"An operator transfers the measured coffee into the assigned bag and records that container once in the manual tally."
					if manual
					else "The filling station transfers the measured dose into the identified bag; line counters retain their own baseline."
				),
				"evidence": "Material-to-container identity and an exclusive route/run assignment; no bag is counted on both routes.",
				"shared": False,
			},
			{
				"id": "seal",
				"title": "Seal and label",
				"action": (
					"An operator uses the locally approved sealing and labeling method, preserving the package-lot identity."
					if manual
					else "The line seals and labels the bag; a person verifies package identity and integrity against the local specification."
				),
				"evidence": "Seal and label checks, packaging-material lot, rejected-container segregation and review of any failure.",
				"shared": False,
			},
			{
				"id": "reconcile",
				"title": "Inspect, reconcile and review",
				"action": "A person reviews fill mass, seal, label and material reconciliation before any package release. Fallback does not bypass a failed check or authorize dispatch.",
				"evidence": "Accepted/rejected bag counts, retained sample, unfilled mass, distinct line-counter and operator-tally evidence, and independent disposition/sign-off.",
				"shared": True,
			},
		],
	}


def make_filling_line(scenarios):
	"""Describe alternate work without changing a replay's recorded facts."""
	statuses = {}
	for scenario in scenarios:
		packaging = scenario["stages"]["packaging"]
		if packaging["status"] == "pending" or not packaging["record_id"]:
			state = "not_reached"
			note = "Packaging was not reached. The upstream hold blocks both filling routes; no manual output or release is recorded."
		elif packaging["status"] in {"held", "attention"}:
			state = "review"
			note = (
				"Missing machine state remains Unknown; absence of telemetry does not authorize fallback or establish manual output. Existing counter differences and unfilled inventory stay unchanged."
				if scenario["oee"]["ledger"]["unknown_minutes"]
				else "The recorded package lot needs human review. A manual route does not resolve a package concern or change the prior release and delivery history."
			)
		else:
			state = "recorded"
			note = "The existing line-based packaging record remains the replay evidence. Viewing the manual plan does not create operator output, a changeover or another package lot."
		statuses[scenario["id"]] = {"state": state, "note": note, "manual_output_recorded": False}
	return {
		"id": "DEMO-COFFEE-FILLING",
		"product_kind": "bags",
		"stage_id": "packaging",
		"title": "One lot, two filling routes",
		"description": "Compare a roasted-coffee bag line with a manual operator fallback. These are sample work plans on the same asset framework; changing the view does not change scenario records or operate equipment.",
		"upstream_record_id": "DEMO-ROAST-01",
		"output_record_id": "DEMO-PACK-01",
		"routes": [_route(False), _route(True)],
		"changeover_checks": [
			"A person reviews route availability, the reason and timestamp, operator readiness and authorization; missing telemetry is not proof of line failure.",
			"Preserve all quality holds. Review local isolation, hygiene, scale readiness and package specifications before assigning manual work.",
			"Record the last line-counter baseline/final observation and any uncertain in-process bags. Assign a unique lot/run split and quantity before opening a separate operator tally.",
			"Keep accepted bags, rejects, retained sample and unfilled inventory reconciled to their assigned material. Never count the same container in both line and manual output.",
			"Keep machine OEE and Unknown time unchanged; manual tallies do not create machine running time or repair missing counters.",
			"An independent person reviews failures and release evidence. Returning to the line needs its own readiness review and counter baseline; dispatch and cup handoff remain separate events.",
		],
		"scenario_status": statuses,
	}


def filling_instructions(scenarios):
	"""Build Draft WI schema examples with no fabricated capture outcomes."""
	result = []
	for manual in (False, True):
		route = _route(manual)
		identity = route["instruction_id"]
		definitions = [
			(
				"Identify released lots",
				"Text",
				"",
				"Record the roast lot, packaging-material lot and approved release reference. An upstream quality hold blocks both routes.",
			),
			(
				"Record operator, time and route reason",
				"Text",
				"",
				"Record operator identity, timestamp, selected route, changeover reason and authorization reference. No authorization is supplied by this sample.",
			),
			(
				"Assign exclusive material and container identities",
				"Text",
				"",
				"Record the lot/run split, allocated mass, container range and uncertain in-process bags. Prevent any container or quantity from appearing in both route totals.",
			),
			(
				"Record starting evidence and boundary",
				"Text",
				"",
				"Record observed line-counter baseline/final values at the boundary, or identify unavailable evidence explicitly. Open a separate operator tally for manual work; never replace counters with a tally or estimate missing output.",
			),
			(
				"Review readiness, scale and tare",
				"Pass/Fail",
				"",
				"Review local isolation/hygiene, line or workstation clearance, scale-check evidence and empty-bag tare. Stop for unresolved readiness checks.",
			),
			(
				"Record net fill mass",
				"Number",
				"g",
				"Record the observed net mass with container/sample identity and time. Review it against the locally approved specification; the demo does not supply release limits.",
			),
			(
				"Record filled-container identity",
				"Text",
				"",
				"Link the source material and filled container to exactly one line run or manual operator tally. Selecting a route in this demo does not create a fill record.",
			),
			(
				"Check seal and lot label",
				"Pass/Fail",
				"",
				"Record seal integrity and package-lot label checks, segregate rejected containers and attach the evidence for review. A failed check is not bypassed by switching routes.",
			),
			(
				"Record accepted bag count",
				"Number",
				"bags",
				"Record accepted bags from this route's own evidence only. Keep line-counter deltas and operator tallies separately identified.",
			),
			(
				"Record rejected bag count",
				"Number",
				"bags",
				"Record rejected bags and their disposition separately from accepted bags; preserve their material contribution in the reconciliation.",
			),
			(
				"Record unfilled inventory",
				"Number",
				"kg",
				"Record the remaining unfilled coffee mass with lot identity and timestamp; do not infer it from missing telemetry.",
			),
			(
				"Review reconciliation and disposition",
				"Pass/Fail",
				"",
				"Attach accepted/rejected totals, retained-sample mass and unfilled inventory to the assigned material reconciliation. An independent reviewer records disposition and any release; dispatch and cup handoff are separate.",
			),
		]
		steps = []
		for title, capture, unit, instruction in definitions:
			step = {
				"doctype": "Work Instruction Step",
				"title": title,
				"capture": capture,
				"instruction": instruction,
				"post_measurement": 0,
			}
			if unit:
				step["unit"] = unit
			if capture == "Pass/Fail":
				step.update(stop_on_fail=1, sign_off_role="FoaMES Quality")
			steps.append(step)
		result.append(
			{
				"id": identity,
				"title": "Review manual operator filling" if manual else "Review automated line filling",
				"stage_ids": ["packaging"],
				"asset_ids": [route["asset_id"]],
				"revision": 1,
				"status": "Draft",
				"document": {
					"doctype": "Work Instruction",
					"name": identity,
					"instruction_code": identity,
					"title": "Review manual operator filling" if manual else "Review automated line filling",
					"revision": 1,
					"status": "Draft",
					"operation": "packaging",
					"machine": route["asset_id"],
					"description": "Fictional draft for review; no executed run, measurements, operator sign-off or approval is supplied.",
					"safety_notes": "Local equipment, isolation, hygiene, training and product specifications require approval before use. This example is not an operating procedure.",
					"steps": steps,
				},
				"source_definition": "foames/foames_mes/doctype/work_instruction/work_instruction.json",
				"sample_evaluations": {scenario["id"]: None for scenario in scenarios},
				"steps": [
					{
						"title": step["title"],
						"instruction": step["instruction"],
						"document": deepcopy(step),
						"acceptance": "Local approved criteria and human review are required. No result or release is recorded in this sample.",
						"evidence": "Record the identified operator, timestamp, material/run reference and supporting check or measurement. No real evidence is supplied.",
					}
					for step in steps
				],
			}
		)
	return result
