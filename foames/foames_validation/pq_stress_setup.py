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

"""Prepare a bench test site for the PQ stress runner. Test sites only.

    ./bench.sh bench execute foames.foames_validation.pq_stress_setup.prepare \\
        --kwargs '{"out": "/tmp/pq-credentials.json"}'

Creates the probe machine (source id `pq-stress-probe`), sets a fresh webhook secret, and makes API
keys for Administrator, then writes the three to `out` (not to the console, so they stay out of
logs). Refuses unless the site has `allow_tests` set, which only test benches have.
"""

from __future__ import annotations

import json
import os
import secrets

import frappe
from frappe import _

PROBE = "PQ-STRESS-PROBE"


def prepare(out: str, source_id: str = "pq-stress-probe", user: str = "Administrator") -> str:
	if not frappe.conf.get("allow_tests"):
		frappe.throw(_("pq_stress_setup only runs on a test site (allow_tests is not set)"))
	if not frappe.db.exists("Machine", PROBE):
		frappe.get_doc(
			{"doctype": "Machine", "code": PROBE, "title": "PQ stress probe", "source_id": source_id}
		).insert(ignore_permissions=True)
	webhook_secret = secrets.token_hex(32)
	settings = frappe.get_single("Machine Data Settings")
	settings.webhook_secret = webhook_secret
	settings.save(ignore_permissions=True)
	from frappe.core.doctype.user.user import generate_keys

	api_secret = generate_keys(user)["api_secret"]
	api_key = frappe.db.get_value("User", user, "api_key")
	# The stress client is a separate process that signs in with these keys and the webhook secret
	# right away, so they must be committed before the credentials file is written.
	frappe.db.commit()  # nosemgrep
	fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
	with os.fdopen(fd, "w") as fh:
		json.dump(
			{
				"FOAMES_API_KEY": api_key,
				"FOAMES_API_SECRET": api_secret,
				"FOAMES_WEBHOOK_SECRET": webhook_secret,
				"source_id": source_id,
			},
			fh,
		)
	return out
