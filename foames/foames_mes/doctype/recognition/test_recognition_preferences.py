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


"""Who may change recognition preferences: everyone for themselves, settings editors for others."""

import frappe

from foames.foames_mes.doctype.recognition.recognition import (
	get_my_recognition_preferences,
	recognition_settings,
	set_my_recognition_preferences,
)
from foames.tests_compat import IntegrationTestCase
from foames.tests_helpers import as_user, make_user

NO_ROLES = "t-recpref-none@example.com"
OPERATOR = "t-recpref-op@example.com"
OTHER = "t-recpref-other@example.com"
SUPERVISOR = "t-recpref-sup@example.com"


class TestRecognitionPreferences(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		make_user(NO_ROLES)
		make_user(OPERATOR, "FoaMES Operator")
		make_user(OTHER, "FoaMES Operator")
		make_user(SUPERVISOR, "FoaMES Supervisor")
		settings = frappe.get_single("Recognition Settings")
		settings.set("opt_out", [])
		settings.flags.ignore_permissions = True
		settings.save()

	def test_anyone_can_opt_themselves_out_without_recognition_access(self):
		with as_user(NO_ROLES):
			self.assertFalse(frappe.has_permission("Recognition", "read"))
			prefs = set_my_recognition_preferences(show_on_floor=0, milestones=0)
			self.assertEqual(prefs, {"show_on_floor": False, "milestones": False})
			self.assertEqual(get_my_recognition_preferences(), prefs)
		settings = recognition_settings()
		self.assertIn(NO_ROLES, settings.hidden)
		self.assertIn(NO_ROLES, settings.no_automatic)

	def test_naming_yourself_is_the_same_as_the_default(self):
		with as_user(OPERATOR):
			prefs = set_my_recognition_preferences(show_on_floor=0, milestones=1, user=OPERATOR)
		self.assertEqual(prefs, {"show_on_floor": False, "milestones": True})

	def test_changing_someone_else_needs_settings_write(self):
		with as_user(OPERATOR), self.assertRaises(frappe.PermissionError):
			set_my_recognition_preferences(show_on_floor=0, milestones=0, user=OTHER)
		self.assertNotIn(OTHER, recognition_settings().hidden)

	def test_settings_editor_can_change_someone_else(self):
		with as_user(SUPERVISOR):
			prefs = set_my_recognition_preferences(show_on_floor=0, milestones=1, user=OTHER)
		self.assertEqual(prefs, {"show_on_floor": False, "milestones": True})
		self.assertIn(OTHER, recognition_settings().hidden)
		self.assertNotIn(SUPERVISOR, recognition_settings().hidden)

	def test_settings_editor_cannot_name_an_unknown_user(self):
		with as_user(SUPERVISOR), self.assertRaises(frappe.DoesNotExistError):
			set_my_recognition_preferences(show_on_floor=0, user="t-recpref-nobody@example.com")
