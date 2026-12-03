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

frappe.ui.form.on("Concession", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1 || frm.doc.withdrawn) return;
		frm.add_custom_button(__("Record Use"), () => {
			frappe.prompt(
				[
					{ fieldname: "quantity", label: __("Quantity"), fieldtype: "Float", reqd: 1 },
					{ fieldname: "note", label: __("Note"), fieldtype: "Small Text" },
				],
				(values) =>
					frm
						.call({
							method: "foames.foames_validation.doctype.concession.concession.record_use",
							args: { concession: frm.doc.name, ...values },
						})
						.then(() => frm.reload_doc()),
				__("Record Use"),
			);
		});
		frm.add_custom_button(__("Withdraw"), () =>
			frm
				.call({
					method: "foames.foames_validation.doctype.concession.concession.withdraw",
					args: { concession: frm.doc.name },
				})
				.then(() => frm.reload_doc()),
		);
	},
});
