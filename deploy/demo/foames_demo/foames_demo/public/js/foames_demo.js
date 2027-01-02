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

// The notice every visitor to the public demo sees, on the login page and in the desk.
(function () {
	// Frappe's translator where the page has it; the English text otherwise.
	function english(text, args) {
		return text.replace(/\{(\d+)\}/g, (match, i) => (args && i in args ? args[i] : match));
	}
	const translate = typeof __ === "function" ? __ : english;
	const NOTICE = [
		translate("Do not upload sensitive data."),
		translate("Uploads and changes are deleted periodically."),
		// Kept on one line so translation tools find the whole sentence.
		// prettier-ignore
		translate("This server has limited resources and is not representative of real-world performance."),
	].join(" ");

	function show() {
		if (document.getElementById("foames-demo-notice")) {
			return;
		}
		const bar = document.createElement("div");
		bar.id = "foames-demo-notice";
		bar.setAttribute("role", "note");
		const title = document.createElement("strong");
		title.textContent = `${translate("FoaMES public demo.")} `;
		const login = document.createElement("span");
		const credentials = ["demo", "demo"];
		const signIn = translate("Sign in with username {0} and password {1}.", credentials);
		login.textContent = `${signIn} `;
		bar.append(title, login, document.createTextNode(NOTICE));
		document.body.append(bar);
		document.body.classList.add("foames-demo");
	}

	if (document.readyState === "loading") {
		document.addEventListener("DOMContentLoaded", show);
	} else {
		show();
	}
})();
