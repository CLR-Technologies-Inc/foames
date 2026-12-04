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

"""Proposed RTD filling plans, separate from the recorded cafe cup examples."""

from copy import deepcopy

RTD_LINE_ASSET = "DEMO-ASSET-RTD-FILLING"
RTD_MANUAL_ASSET = "DEMO-ASSET-MANUAL-RTD-FILLING"
RTD_LINE_INSTRUCTION = "DEMO-WI-RTD-FILLING-LINE"
RTD_MANUAL_INSTRUCTION = "DEMO-WI-RTD-FILLING-MANUAL"


def _route(manual):
	return {
		"id": "manual" if manual else "line",
		"label": "Manual beverage filling" if manual else "Ready-to-drink filling line",
		"asset_id": RTD_MANUAL_ASSET if manual else RTD_LINE_ASSET,
		"instruction_id": RTD_MANUAL_INSTRUCTION if manual else RTD_LINE_INSTRUCTION,
		"summary": (
			"A proposed operator-measured bottle/cup filling route for an authorized bulk beverage allocation. No RTD output is recorded."
			if manual
			else "A proposed bulk beverage filling, closing and labeling line. The existing filter and espresso cups do not establish an RTD production batch."
		),
		"steps": [
			{
				"id": "release",
				"title": "Review beverage and process release",
				"action": "A person reviews the bulk beverage lot, recipe/process approval, product disposition and intended container. A held product cannot enter either route.",
				"evidence": "Bulk-lot identity, recipe/process revision, release reference, assigned quantity and approved product-specific hygiene and storage requirements. No validation or shelf life is supplied.",
				"shared": True,
			},
			{
				"id": "prepare",
				"title": "Prepare containers and station",
				"action": "An operator reviews bottle/cup and closure identity, condition, line/workstation clearance, approved hygiene procedures and measuring-device readiness before filling.",
				"evidence": "Container/closure lots, hygiene and readiness check records, operator, timestamp, route reason and any authorized changeover boundary.",
				"shared": False,
			},
			{
				"id": "fill",
				"title": "Measure and fill the beverage",
				"action": (
					"An operator measures each assigned fill using the reviewed device and locally approved fill specification, then identifies the container in a separate manual tally."
					if manual
					else "The proposed filling station meters the assigned beverage into identified containers under its approved fill specification; its counter evidence would stay separate from manual tallies."
				),
				"evidence": "Observed net fill quantity and unit, device/sample/container identity, timestamp and exclusive bulk-lot/run allocation. No fill target or measured output is supplied.",
				"shared": False,
			},
			{
				"id": "close",
				"title": "Close or cap the container",
				"action": (
					"An operator applies the approved closure method and retains container identity for the required integrity check."
					if manual
					else "The proposed closing/capping station applies the approved closure, with operator review of the required integrity evidence."
				),
				"evidence": "Closure lot, container identity, integrity-check result and rejected-container disposition. This sample defines no closure settings.",
				"shared": False,
			},
			{
				"id": "label",
				"title": "Label and inspect",
				"action": "A person verifies the container's product/lot label and required fill/closure checks. Any date or storage statement must come from the approved product specification.",
				"evidence": "Label revision, product/lot linkage, inspection results and evidence for any required date/storage claim; no shelf-life value is provided here.",
				"shared": False,
			},
			{
				"id": "reconcile",
				"title": "Reconcile and review storage release",
				"action": "A person reconciles filled containers, rejects, samples/loss and unfilled bulk beverage, then reviews disposition and any transfer to storage. Apply cold-chain custody only where the approved product/process requires it.",
				"evidence": "Separate route totals, bulk-to-container reconciliation, operator/reviewer references, storage requirements and custody evidence where applicable. No container release or handoff occurs in this preview.",
				"shared": True,
			},
		],
	}


def make_rtd_filling_line(scenarios):
	statuses = {}
	for scenario in scenarios:
		if scenario["stages"]["brewing"]["status"] == "pending":
			state = "not_reached"
			note = "The upstream quality hold blocks downstream work. This RTD branch remains a proposal; neither filling route has produced a bulk batch or container."
		elif scenario["id"] == "recall":
			state = "review"
			note = "Review the existing package concern before assigning any future beverage lot. No RTD batch or container exists in this replay, so this view does not extend the recorded recall genealogy."
		else:
			state = "proposed"
			note = "Proposed RTD branch only. A separately released bulk beverage lot and container lot would be required; the sampled filter or espresso cup is not RTD production evidence."
		statuses[scenario["id"]] = {"state": state, "note": note, "manual_output_recorded": False}
	return {
		"id": "DEMO-RTD-FILLING",
		"product_kind": "rtd",
		"stage_id": "brewing",
		"title": "Ready-to-drink filling",
		"description": "Explore a proposed bottle/cup filling branch after bulk beverage preparation and product/process release, with a manual operator alternative. The current cafe brew samples do not supply a bulk RTD batch, safety validation or filled containers.",
		"proposed_upstream_record_id": "DEMO-RTD-BULK-01",
		"proposed_output_record_id": "DEMO-RTD-PACK-01",
		"routes": [_route(False), _route(True)],
		"changeover_checks": [
			"Review the approved product/recipe, process release and any upstream hold before allocating bulk beverage to either route. This demo provides no safety time, temperature, treatment or shelf-life specification.",
			"A person reviews the changeover reason, time, operator readiness, hygiene/clearance, container and closure lots and measuring-device checks. Missing telemetry does not authorize manual filling.",
			"Assign separate lot/run splits and container identities; record the line-counter boundary and uncertain in-process containers before opening a manual tally. Do not count the same beverage or container twice.",
			"Retain fill, closure and label inspections on both routes. A failed check needs disposition and cannot be bypassed by selecting the fallback.",
			"Reconcile accepted/rejected containers, samples/loss and unfilled bulk quantity using recorded units. Do not infer mass from volume without an applicable measured conversion.",
			"An independent reviewer records release, approved storage requirements and custody evidence, including cold-chain evidence only when applicable. Return to the line requires its own readiness review and baseline; the preview creates none of these records.",
		],
		"scenario_status": statuses,
	}


def rtd_filling_instructions(scenarios):
	"""Schema-aligned RTD templates with no fabricated acceptance or run results."""
	result = []
	for manual in (False, True):
		route = _route(manual)
		identity = route["instruction_id"]
		title = "Review manual ready-to-drink filling" if manual else "Review ready-to-drink line filling"
		definitions = [
			(
				"Identify released bulk beverage and process",
				"Text",
				"",
				"Record the bulk beverage lot, recipe/process revision and release reference. Confirm the intended container and applicable product-specific hygiene/storage requirements. Do not use a cafe cup as a bulk-batch record.",
			),
			(
				"Record operator, timestamp and route authorization",
				"Text",
				"",
				"Record the operator, timestamp, route reason and authorization reference. Record exclusive lot/run allocation, assigned quantity and container identities, including any uncertain in-process containers.",
			),
			(
				"Review container and station readiness",
				"Pass/Fail",
				"",
				"Review container/closure lot and condition, local hygiene/clearance and measuring-device readiness evidence. Stop for unresolved readiness or upstream holds.",
			),
			(
				"Record route evidence boundary",
				"Text",
				"",
				"Identify line-counter baseline/final observations or their absence, and the separate manual tally where applicable. Keep operator quantities and line counts distinct; do not infer missing output or machine running time.",
			),
			(
				"Record observed net fill volume",
				"Number",
				"mL",
				"Record observed net beverage volume, container/sample identity and timestamp against the locally approved specification. No fill target, tolerance or conversion to mass is supplied.",
			),
			(
				"Check closure and lot label",
				"Pass/Fail",
				"",
				"Attach closure-integrity and product/lot label checks, including references for any approved date/storage statements. Segregate rejected containers and review failures on either route.",
			),
			(
				"Record accepted container count",
				"Number",
				"containers",
				"Record accepted containers from this route's own evidence only. Preserve bulk-to-container identity and do not duplicate another route's tally.",
			),
			(
				"Record rejected container count",
				"Number",
				"containers",
				"Record rejected containers, their contained beverage quantity and disposition separately from accepted containers.",
			),
			(
				"Record remaining bulk beverage volume",
				"Number",
				"L",
				"Record unfilled bulk beverage with lot identity and timestamp. Record samples/loss and their units separately; do not infer a mass conversion or production quantity.",
			),
			(
				"Record reconciliation and storage evidence",
				"Text",
				"",
				"Attach route totals and bulk-to-container reconciliation, including accepted/rejected fill quantities, samples/loss and unfilled bulk. Record approved storage and custody requirements, with cold-chain evidence only if the product/process requires it.",
			),
			(
				"Review disposition and storage release",
				"Pass/Fail",
				"",
				"An independent reviewer checks reconciliation, product/process release and applicable storage/custody evidence before recording any release. This draft supplies no safety process, temperature, time or shelf life; dispatch remains a separate recorded handoff.",
			),
		]
		steps = []
		for step_title, capture, unit, instruction in definitions:
			step = {
				"doctype": "Work Instruction Step",
				"title": step_title,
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
				"title": title,
				"stage_ids": ["brewing"],
				"asset_ids": [route["asset_id"]],
				"revision": 1,
				"status": "Draft",
				"document": {
					"doctype": "Work Instruction",
					"name": identity,
					"instruction_code": identity,
					"title": title,
					"revision": 1,
					"status": "Draft",
					"operation": "RTD filling",
					"machine": route["asset_id"],
					"description": "Proposed RTD template, not an approved recipe/process, executed run or release record. No filled-container batch or measurement is provided.",
					"safety_notes": "Product/process validation, hygiene, equipment readiness, storage and custody requirements must come from approved local evidence. No safety treatment or shelf-life specification is supplied.",
					"steps": steps,
				},
				"source_definition": "foames/foames_mes/doctype/work_instruction/work_instruction.json",
				"sample_evaluations": {scenario["id"]: None for scenario in scenarios},
				"steps": [
					{
						"title": step["title"],
						"instruction": step["instruction"],
						"document": deepcopy(step),
						"acceptance": "Approved product/process criteria and independent review are required. No result or release is recorded.",
						"evidence": "Identified operator, timestamp, bulk/container/run references and supporting records must be supplied in a real implementation; this example provides none.",
					}
					for step in steps
				],
			}
		)
	return result
