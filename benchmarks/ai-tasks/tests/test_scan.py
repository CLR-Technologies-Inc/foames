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

	def test_suite_sources_are_clean(self):
		found = scan.scan_tree(helpers.SUITE / "tasks")
		self.assertEqual([f"{f.path}:{f.line} {f.kind}" for f in found], [])


if __name__ == "__main__":
	unittest.main()
