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

frappe.ui.form.on("Deviation", {
	refresh(frm) {
		if (frm.is_new() || ["Closed", "Cancelled"].includes(frm.doc.status)) return;
		if (!frm.doc.capa) {
			frm.add_custom_button(__("Create CAPA"), () =>
				frm
					.call({
						method: "foames.foames_validation.doctype.deviation.deviation.make_capa",
						args: { deviation: frm.doc.name },
					})
					.then((r) => frappe.set_route("Form", "CAPA", r.message))
			);
		}
		if (frm.doc.open_items) {
			frm.dashboard.set_headline(
				__("Open items: {0}", [
					frappe.utils.escape_html(frm.doc.open_items).replace(/\n/g, "; "),
				])
			);
		}
	},
});
