// Copyright 2026 CLR Technologies Inc.
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.
//
// SPDX-License-Identifier: Apache-2.0

frappe.ui.form.on("Validation Protocol", {
	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Add Criteria from IQ Template"), () =>
				add_from_template(frm)
			);
		}
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("New Execution"), () =>
				frappe.new_doc("Validation Execution", { protocol: frm.doc.name })
			);
		}
	},
});

function add_from_template(frm) {
	// skipcq: JS-0067 -- Frappe client-script helper, file-scoped by convention
	frappe
		.call(
			"foames.foames_validation.doctype.validation_protocol.validation_protocol.get_iq_templates"
		)
		.then((r) => {
			const options = (r.message || []).map((t) => t.name);
			frappe.prompt(
				[
					{
						fieldname: "template",
						label: __("Template"),
						fieldtype: "Select",
						options,
						reqd: 1,
					},
				],
				(values) =>
					frappe
						.call(
							"foames.foames_validation.doctype.validation_protocol.validation_protocol.get_iq_template",
							{ name: values.template }
						)
						.then((rows) => {
							(rows.message || []).forEach((row) => frm.add_child("criteria", row));
							frm.refresh_field("criteria");
							frm.dirty();
						}),
				__("Add Criteria from IQ Template")
			);
		});
}
