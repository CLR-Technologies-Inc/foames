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

frappe.ui.form.on("Pending Write", {
	refresh(frm) {
		const colors = {
			"Awaiting Sign-off": "orange",
			Approved: "blue",
			Released: "green",
			Executed: "green",
			Rejected: "red",
			Blocked: "red",
			Failed: "red",
			Withdrawn: "gray",
		};
		frm.page.set_indicator(__(frm.doc.status), colors[frm.doc.status] || "gray");
		frm.add_custom_button(__("Audit Log"), () =>
			frappe.set_route("List", "Write Audit Log", { pending_write: frm.doc.name })
		);
		frm.add_custom_button(__("Verify Seal"), () =>
			frappe
				.call("foames.foames_kernel.write_gate.verify_pending_write", {
					pending_write: frm.doc.name,
				})
				.then((r) => {
					const verification = r.message || {};
					const sig =
						verification.signature_ok === null
							? __("not signed")
							: verification.signature_ok
							? __("intact")
							: __("DOES NOT MATCH");
					frappe.msgprint(
						__("Payload: {0}. Signature: {1}.", [
							verification.payload_ok ? __("intact") : __("DOES NOT MATCH"),
							sig,
						])
					);
				})
		);
		for (const [label, fmt, ext, type] of [
			[__("PROV-JSON"), "prov-json", "prov.json", "application/json"],
			[__("PROV-N"), "prov-n", "provn", "text/provenance-notation"],
		]) {
			frm.add_custom_button(
				label,
				() =>
					frappe
						.call("foames.foames_kernel.write_provenance.get_write_provenance", {
							pending_write: frm.doc.name,
							fmt,
						})
						.then((r) => {
							const text =
								typeof r.message === "string"
									? r.message
									: JSON.stringify(r.message, null, 1);
							const url = URL.createObjectURL(new Blob([text], { type }));
							const link = document.createElement("a");
							link.href = url;
							link.download = `${frm.doc.name}.${ext}`;
							document.body.appendChild(link);
							link.click();
							link.remove();
							// Revoke after the browser has started the download.
							setTimeout(() => URL.revokeObjectURL(url), 1000);
						}),
				__("Provenance")
			);
		}
		if (frm.doc.status === "Awaiting Sign-off") {
			frm.add_custom_button(__("Sign Off"), () => sign(frm)).addClass("btn-primary");
		}
	},
});

function sign(frm) {
	// skipcq: JS-0067 -- Frappe client-script helper, file-scoped by convention
	const dialog = new frappe.ui.Dialog({
		title: __("Electronic signature"),
		fields: [
			{
				fieldtype: "HTML",
				options: `<p>${__(
					"You are signing {0}: {1}. Your name, the time, the meaning and your reason are recorded with this write and in the audit log.",
					[
						frappe.utils.escape_html(frm.doc.name),
						frappe.utils.escape_html(frm.doc.summary || frm.doc.action),
					]
				)}</p>`,
			},
			{
				fieldname: "meaning",
				fieldtype: "Select",
				label: __("Meaning"),
				options: "Approved\nRejected",
				default: "Approved",
				reqd: 1,
			},
			{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
			{
				fieldname: "password",
				fieldtype: "Password",
				label: __("Your password"),
				reqd: 1,
				description: __("Re-enter your password to sign as {0}.", [
					frappe.session.user_fullname,
				]),
			},
		],
		primary_action_label: __("Sign"),
		primary_action(values) {
			frappe
				.call({
					method: "foames.foames_kernel.write_gate.sign_pending_write",
					args: { pending_write: frm.doc.name, ...values },
					freeze: true,
				})
				.then(() => {
					dialog.hide();
					frm.reload_doc();
				});
		},
	});
	dialog.show();
}
