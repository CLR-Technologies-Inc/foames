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
	const NOTICE =
		"Do not upload sensitive data. Uploads and changes are deleted periodically. " +
		"This server has limited resources and is not representative of real-world performance.";

	function show() {
		if (document.getElementById("foames-demo-notice")) {
			return;
		}
		const bar = document.createElement("div");
		bar.id = "foames-demo-notice";
		bar.setAttribute("role", "note");
		const title = document.createElement("strong");
		title.textContent = "FoaMES public demo. ";
		const login = document.createElement("span");
		login.textContent = "Sign in with username demo and password demo. ";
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
