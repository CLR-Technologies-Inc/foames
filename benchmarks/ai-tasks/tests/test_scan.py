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

"""The secret and personal-data scan. This file is on the scan's allow list because its test
strings are the patterns themselves."""

import unittest

from foames_ai_tasks import scan

from tests import helpers


class Scan(unittest.TestCase):
	def kinds(self, text):
		return {f.kind for f in scan.scan_text(text)}

	def test_finds_secrets_and_personal_data(self):
		self.assertIn("e-mail address", self.kinds("contact jane.doe@example.com"))
		self.assertIn("private key", self.kinds("-----BEGIN RSA PRIVATE KEY-----"))
		self.assertIn("AWS access key", self.kinds("AKIAABCDEFGHIJKLMNOP"))
		self.assertIn("API key or password assignment", self.kinds("password = 'hunter2hunter2xx'"))
		self.assertIn("URL with credentials", self.kinds("https://user:pw@host.example/x"))
		self.assertIn("IPv4 address", self.kinds("plc at 10.1.2.3"))
		self.assertIn("internal host name", self.kinds("historian.corp"))
		self.assertIn("phone number", self.kinds("call 555-123-4567"))
		self.assertIn("payment card number", self.kinds("4012 8888 8888 1881"))
		self.assertIn("honorific and name", self.kinds("ask Dr. Smith"))

	def test_quiet_on_plant_text(self):
		self.assertEqual(
			self.kinds("press 3 down 20 min at 07:15, part 4711, lot 2026-11-03, torque 12.5 Nm"), set()
		)

	def test_digits_inside_a_digest_are_not_a_card(self):
		# this digest holds a run of 16 digits that passes the Luhn check
		digest = "f391b239c2cd14cad802dd1187306940b5e320abf8468af60a4514276688254330b"
		self.assertNotIn("payment card number", self.kinds(f'"generator_sha256": "{digest}"'))
		self.assertIn("payment card number", self.kinds('"card": "4514276688254330"'))

	def test_suite_sources_are_clean(self):
		found = scan.scan_tree(helpers.SUITE / "tasks")
		self.assertEqual([f"{f.path}:{f.line} {f.kind}" for f in found], [])


if __name__ == "__main__":
	unittest.main()
