#!/usr/bin/env python3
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

"""End-to-end checks of a running demo, from outside, as a visitor would use it.

	python3 deploy/demo/smoke_test.py visit http://127.0.0.1:8080   # before a reset
	python3 deploy/demo/smoke_test.py after-reset http://127.0.0.1:8080

`visit` signs in as the shared demo account, reads the coffee records, checks every guard rail,
then leaves a changed record and an upload behind. `after-reset` checks that both are gone and
the seed is back. Standard library only; .github/workflows/demo.yml runs it.
"""

from __future__ import annotations

import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime

# Each visit's Machine gets a fresh suffix (codes are unique), so the visit can run again before
# a reset. Frappe accepts the same upload again, so the file keeps one name.
VISITOR_MACHINE = "VISITOR-SMOKE-TEST"
DEMO_USER = "demo@example.com"
VISITOR_FILE = "visitor-note.txt"
PACKAGING = "DEMO-ASSET-PACKAGING"
REPLAY_SHIFT = "Coffee demo replay"
NOTICE = "Uploads and changes are deleted periodically"
SEEDED = {
	"Facility Zone": ["DEMO-ASSET-LAND", "DEMO-ZONE-SHED"],
	"Machine": [PACKAGING, "DEMO-ASSET-ROASTING", "DEMO-ASSET-ESPRESSO"],
	"Work Instruction": ["DEMO-WI-HARVEST", "DEMO-WI-PACKAGING"],
	"Crop Season": ["DEMO-CROP-SEASON", "DEMO-FORAGE-SEASON"],
	"Livestock Group": ["DEMO-DAIRY-GROUP"],
	"Farm Transfer": ["DEMO-TRANSFER-FEED"],
	"NPI Program": ["DEMO-NPI-ARABICA"],
	"Validation Protocol": ["DEMO-VP-ARABICA-IQ"],
	"Workspace": ["Coffee Demo"],
}


class Client:
	def __init__(self, base: str):
		self.base = base.rstrip("/")
		self.opener = urllib.request.build_opener(
			urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
		)

	def request(self, method: str, path: str, data=None, headers=None):
		"""(status, headers, body text). HTTP errors are returned, not raised."""
		body = None
		headers = dict(headers or {})
		if isinstance(data, dict):
			body = urllib.parse.urlencode(data).encode()
			headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
		elif isinstance(data, bytes):
			body = data
		headers.setdefault("Accept", "application/json")
		req = urllib.request.Request(self.base + path, data=body, method=method, headers=headers)
		try:
			with self.opener.open(req, timeout=60) as response:
				return response.status, response.headers, response.read().decode("utf-8", "replace")
		except urllib.error.HTTPError as error:
			return error.code, error.headers, error.read().decode("utf-8", "replace")

	def login(self, user="demo", password="demo"):
		return self.request("POST", "/api/method/login", {"usr": user, "pwd": password})

	def names(self, doctype: str) -> set[str]:
		query = urllib.parse.urlencode({"fields": '["name"]', "limit_page_length": 0})
		status, _, text = self.request("GET", f"/api/resource/{urllib.parse.quote(doctype)}?{query}")
		expect(status == 200, f"list {doctype}: HTTP {status} {text[:300]}")
		return {row["name"] for row in json.loads(text)["data"]}

	def upload(self, name: str, content: bytes):
		boundary = uuid.uuid4().hex
		file_header = (
			f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
			+ "Content-Type: application/octet-stream\r\n\r\n"
		)
		parts = [
			f'--{boundary}\r\nContent-Disposition: form-data; name="is_private"\r\n\r\n0\r\n'.encode(),
			file_header.encode() + content + b"\r\n",
			f"--{boundary}--\r\n".encode(),
		]
		return self.request(
			"POST",
			"/api/method/upload_file",
			b"".join(parts),
			{"Content-Type": f"multipart/form-data; boundary={boundary}"},
		)


FAILURES: list[str] = []


def expect(condition: bool, message: str) -> None:
	print(("ok    " if condition else "FAIL  ") + message)
	if not condition:
		FAILURES.append(message)


def check_seed(client: Client) -> None:
	for doctype, names in SEEDED.items():
		present = client.names(doctype)
		for name in names:
			expect(name in present, f"{doctype} {name} is seeded and readable by the demo account")
	query = urllib.parse.urlencode(
		{
			"fields": '["timestamp","event_type"]',
			"filters": json.dumps([["machine", "=", PACKAGING]]),
			"limit_page_length": 0,
		}
	)
	status, _, text = client.request("GET", f"/api/resource/Machine Event?{query}".replace(" ", "%20"))
	expect(status == 200, f"packaging replay events are readable (HTTP {status})")
	rows = json.loads(text).get("data", []) if status == 200 else []
	expect(len(rows) >= 5, f"packaging replay has its state and count events ({len(rows)})")
	if rows:
		latest = max(datetime.fromisoformat(r["timestamp"]) for r in rows)
		expect(
			abs((datetime.now() - latest).total_seconds()) < 36 * 3600,
			f"replay window ends recently ({latest})",
		)
	query = urllib.parse.urlencode(
		{
			"fields": '["good_count","scrap_count","planned_downtime_minutes","oee"]',
			# The scheduler's daily OEE job adds its own periods for the machine over time.
			"filters": json.dumps([["machine", "=", PACKAGING], ["shift", "=", REPLAY_SHIFT]]),
		}
	)
	status, _, text = client.request("GET", f"/api/resource/OEE Period?{query}".replace(" ", "%20"))
	expect(status == 200, f"the replay's OEE Period is readable (HTTP {status})")
	periods = json.loads(text).get("data", []) if status == 200 else []
	expect(len(periods) == 1, f"the replay has one OEE Period ({len(periods)})")
	if periods:
		period = periods[0]
		expect(
			period["good_count"] > 0 and period["planned_downtime_minutes"] > 0 and period["oee"] > 0,
			f"the OEE Period carries counts, planned downtime and OEE ({period})",
		)


def visit(base: str) -> None:
	guest = Client(base)
	status, headers, text = guest.request("GET", "/login", headers={"Accept": "text/html"})
	expect(status == 200, f"login page answers (HTTP {status})")
	expect("foames_demo" in text, "login page loads the demo notice")
	expect("noindex" in (headers.get("X-Robots-Tag") or ""), "pages ask search engines not to index them")
	status, _, script = guest.request("GET", "/assets/foames_demo/js/foames_demo.js")
	expect(status == 200 and NOTICE in script, "the notice script carries the notice text")
	status, _, _ = guest.request(
		"POST",
		"/api/method/frappe.core.doctype.user.user.sign_up",
		{"email": "visitor@example.com", "full_name": "Visitor", "redirect_to": "/"},
	)
	expect(status in (403, 417), f"sign-up is refused (HTTP {status})")

	client = Client(base)
	status, _, text = client.login()
	expect(status == 200, f"demo / demo signs in (HTTP {status} {text[:200]})")
	check_seed(client)

	status, _, _ = client.request("GET", "/api/resource/User/Administrator")
	expect(status == 403, f"the demo account cannot read the Administrator (HTTP {status})")
	status, _, _ = client.request("GET", "/api/resource/System%20Settings/System%20Settings")
	expect(status == 403, f"the demo account cannot read System Settings (HTTP {status})")
	status, _, _ = client.request(
		"POST",
		"/api/method/frappe.core.doctype.user.user.update_password",
		{"new_password": "changed-by-a-visitor-1234", "old_password": "demo"},
	)
	expect(status == 403, f"the shared password cannot be changed (HTTP {status})")
	fresh = Client(base)
	status, _, _ = fresh.login()
	expect(status == 200, "demo / demo still signs in after the attempt")
	status, _, _ = Client(base).login("Administrator", "admin")
	expect(status != 200, f"Administrator with a guessed password is refused (HTTP {status})")

	status, _, text = client.request(
		"POST",
		"/api/method/frappe.client.rename_doc",
		json.dumps({"doctype": "User", "old_name": DEMO_USER, "new_name": "renamed@example.com"}).encode(),
		{"Content-Type": "application/json"},
	)
	expect(status != 200, f"the shared account cannot be renamed (HTTP {status} {text[:200]})")
	expect(Client(base).login()[0] == 200, "demo / demo still signs in after the rename attempt")

	suffix = uuid.uuid4().hex[:8]
	status, _, text = client.request(
		"POST",
		"/api/resource/Machine",
		json.dumps(
			{"code": f"{VISITOR_MACHINE}-{suffix}", "title": "Left behind by the smoke test"}
		).encode(),
		{"Content-Type": "application/json"},
	)
	expect(status == 200, f"a visitor can create a Machine (HTTP {status} {text[:200]})")
	status, _, text = client.upload(VISITOR_FILE, b"A visitor's note.\n")
	expect(status == 200, f"a small text upload is accepted (HTTP {status} {text[:200]})")
	status, _, _ = client.upload("page.html", b"<script>alert(1)</script>")
	expect(status != 200, f"an HTML upload is refused (HTTP {status})")
	status, _, _ = client.upload("big.pdf", b"%PDF-1.4\n" + b"0" * (4 * 1024 * 1024))
	expect(status == 413, f"an upload over the request limit is refused (HTTP {status})")

	statuses = [Client(base).request("GET", "/api/method/ping")[0] for _ in range(120)]
	expect(
		429 in statuses, f"a burst of requests from one address is rate limited ({statuses.count(429)} x 429)"
	)
	time.sleep(10)


def after_reset(base: str) -> None:
	client = Client(base)
	status, _, _ = client.login()
	expect(status == 200, f"demo / demo signs in after the reset (HTTP {status})")
	check_seed(client)
	machines = client.names("Machine")
	expect(not any(name.startswith(VISITOR_MACHINE) for name in machines), "the visitor's Machines are gone")
	query = urllib.parse.urlencode({"fields": '["file_name"]', "limit_page_length": 0})
	status, _, text = client.request("GET", f"/api/resource/File?{query}")
	expect(status == 200, f"the File list is readable (HTTP {status} {text[:200]})")
	rows = json.loads(text).get("data") if status == 200 else None
	expect(isinstance(rows, list), "the File list answers with its rows")
	files = {row["file_name"] for row in rows or []}
	expect(VISITOR_FILE not in files, "the visitor's upload is gone")
	status, _, _ = client.request("GET", f"/files/{VISITOR_FILE}")
	expect(status == 404, f"the uploaded file is no longer served (HTTP {status})")


def main(argv: list[str]) -> int:
	if len(argv) != 2 or argv[0] not in ("visit", "after-reset"):
		print(__doc__)
		return 2
	(visit if argv[0] == "visit" else after_reset)(argv[1])
	if FAILURES:
		print(f"\n{len(FAILURES)} check(s) failed")
		return 1
	print("\nAll checks passed")
	return 0


if __name__ == "__main__":
	sys.exit(main(sys.argv[1:]))
