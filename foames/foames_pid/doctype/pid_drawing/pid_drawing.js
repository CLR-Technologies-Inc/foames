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

frappe.ui.form.on("PID Drawing", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Open in P&ID Viewer"), () =>
			frappe.set_route("pid-viewer", { drawing: frm.doc.name })
		);
		if (frm.doc.source_format === "DEXPI" && frm.doc.source_file && frm.perm[0].write) {
			frm.add_custom_button(__("Import DEXPI"), () => {
				frm.call({ method: "import_dexpi", doc: frm.doc, freeze: true }).then((r) => {
					const result = r.message || {};
					frappe.msgprint({
						title: __("DEXPI imported"),
						indicator: "green",
						message: __("{0} created, {1} updated. {2} warnings.", [
							(result.created || []).length,
							(result.updated || []).length,
							(result.warnings || []).length,
						]),
					});
					frm.reload_doc();
				});
			});
		}
		frm.add_custom_button(
			__("Suggest signal links"),
			() => pid_suggest_links(frm.doc.name),
			__("Tags")
		);
		frm.add_custom_button(
			__("Export tag register"),
			() => pid_export_register(frm.doc.name),
			__("Tags")
		);
		frm.add_custom_button(
			__("Components"),
			() => frappe.set_route("List", "PID Component", { drawing: frm.doc.name }),
			__("Tags")
		);
	},
});

function pid_export_register(drawing) {
	// skipcq: JS-0067 -- Frappe client-script helper, file-scoped by convention
	frappe.call("foames.foames_pid.api.export_tag_register", { drawing }).then((r) => {
		const blob = new Blob([r.message || ""], { type: "text/csv" });
		const anchor = document.createElement("a");
		anchor.href = URL.createObjectURL(blob);
		anchor.download = `${drawing || "tag-register"}.csv`;
		anchor.click();
		URL.revokeObjectURL(anchor.href);
	});
}

function pid_suggest_links(drawing) {
	// skipcq: JS-0067 -- Frappe client-script helper, file-scoped by convention
	frappe.call("foames.foames_pid.api.suggest_links", { drawing }).then((r) => {
		const links = r.message || [];
		if (!links.length) {
			frappe.msgprint(__("No new links to suggest. Tags already linked are left out."));
			return;
		}
		const esc = frappe.utils.escape_html;
		const rows = links
			.map(
				(l, i) => `<tr>
					<td><input type="checkbox" data-i="${i}" checked></td>
					<td><b>${esc(l.tag)}</b></td>
					<td>${esc(l.machine)}</td>
					<td>${esc(l.event_type || "")} ${esc(l.signal_name || "")}</td>
					<td><small>${esc(l.reason)}</small></td>
				</tr>`
			)
			.join("");
		const dialog = new frappe.ui.Dialog({
			title: __("Suggested signal links"),
			size: "extra-large",
			fields: [{ fieldtype: "HTML", fieldname: "table" }],
			primary_action_label: __("Apply selected"),
			primary_action() {
				const chosen = [];
				dialog.$wrapper.find("input[data-i]:checked").each(function () {
					chosen.push(links[$(this).data("i")]);
				});
				frappe.call("foames.foames_pid.api.apply_links", { links: chosen }).then((res) => {
					frappe.show_alert({
						message: __("{0} tags linked", [(res.message || []).length]),
						indicator: "green",
					});
					dialog.hide();
				});
			},
		});
		const head = [__("Tag"), __("Machine"), __("Signal"), __("Why")]
			.map((label) => `<th>${label}</th>`)
			.join("");
		dialog.fields_dict.table.$wrapper.html(
			`<table class="table table-sm"><thead><tr><th></th>${head}</tr></thead><tbody>${rows}</tbody></table>`
		);
		dialog.show();
	});
}
