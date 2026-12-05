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

"""Test base classes that work on both Frappe v15 and v16."""

from unittest.mock import patch

import frappe

try:
	from frappe.tests import IntegrationTestCase as _IntegrationTestCase
	from frappe.tests.classes import integration_test_case as _frappe_test_case_module
except ImportError:  # Frappe v15
	from frappe.tests.utils import FrappeTestCase as _IntegrationTestCase

	_frappe_test_case_module = None


class IntegrationTestCase(_IntegrationTestCase):
	"""Rolls each test back to a savepoint, so tests in one class do not see each other's records."""

	SAVEPOINT = "foames_test"
	_singles = None

	@classmethod
	def setUpClass(cls):
		# Frappe v16 generates test records for the DocType a test module sits next to and for every
		# DocType reachable through its links. These tests build their own records, and on a site with
		# ERPNext the walk from Agent Suggestion reaches User and from there a DocType of the payments
		# app, which is not installed.
		if _frappe_test_case_module is not None and hasattr(_frappe_test_case_module, "make_test_records"):
			with patch.object(_frappe_test_case_module, "make_test_records", return_value=[]):
				super().setUpClass()
		else:
			super().setUpClass()

	def setUp(self):
		super().setUp()
		# InnoDB only joins the transaction on the first statement that touches a table. Right after
		# the class setup's commit, a bare SAVEPOINT would be taken outside it and ROLLBACK TO would
		# fail with error 1305, so read a row first.
		frappe.db.sql("select name from `tabDocType` limit 1")
		frappe.db.savepoint(self.SAVEPOINT)

	def tearDown(self):
		try:
			frappe.db.rollback(save_point=self.SAVEPOINT)
		except Exception:
			# The savepoint is gone when the connection's transaction ended under the test (Frappe v15
			# does this on some sites). Roll the whole transaction back instead: the class setup
			# committed, so this still leaves only the records the class started with.
			frappe.db.rollback()
		self._forget_rolled_back_singles()
		super().tearDown()

	@classmethod
	def _forget_rolled_back_singles(cls):
		"""Frappe caches single values and documents outside the transaction, so after a rollback
		they still show the writes the test made (the next save then fails with
		TimestampMismatchError). Drop them for this app's singles."""
		if cls._singles is None:
			cls._singles = frappe.get_all(
				"DocType", {"issingle": 1, "module": ("in", frappe.get_module_list("foames"))}, pluck="name"
			)
		value_cache = getattr(frappe.db, "value_cache", None)
		for doctype in cls._singles or []:
			frappe.clear_document_cache(doctype, doctype)
			if isinstance(value_cache, dict):
				value_cache.pop(doctype, None)


__all__ = ["IntegrationTestCase"]
