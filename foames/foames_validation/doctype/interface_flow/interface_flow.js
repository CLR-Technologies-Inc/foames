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

frappe.ui.form.on("Interface Flow", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.retired) return;
		frm.add_custom_button(__("Record Check"), () =>
			frappe.prompt(
				[
					{
						fieldname: "result",
						label: __("Result"),
						fieldtype: "Select",
						options: ["Pass", "Fail"],
						reqd: 1,
					},
					{ fieldname: "notes", label: __("Notes"), fieldtype: "Small Text" },
					{ fieldname: "evidence", label: __("Evidence"), fieldtype: "Attach" },
				],
				(values) =>
					frm
						.call({
							method: "foames.foames_validation.doctype.interface_flow.interface_flow.record_check",
							args: { flow: frm.doc.name, ...values },
						})
						.then(() => frm.reload_doc()),
				__("Record Check"),
			),
		);
	},
});
