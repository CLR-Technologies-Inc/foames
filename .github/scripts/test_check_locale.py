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

"""Tests for check_locale.py: the shipped catalogs pass, and each kind of mistake is caught.

Run from the repository root:

    python -m unittest discover -s .github/scripts -p "test_*.py" -v
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_locale as check

REPO = Path(__file__).resolve().parents[2]

HEADER = 'msgid ""\nmsgstr ""\n"Language: {lang}\\n"\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
TEMPLATE = 'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
BODY = 'msgid "Machine {{0}} stopped"\nmsgstr "{text}"\n\nmsgctxt "Label"\nmsgid "Line"\nmsgstr ""\n'


class ShippedCatalogs(unittest.TestCase):
	def test_the_repository_passes(self):
		self.assertEqual(check.check(REPO / check.LOCALE), [])

	def test_every_language_holds_the_template(self):
		template = check.template_keys(REPO / check.LOCALE / check.TEMPLATE)
		self.assertTrue(template)
		for po in (REPO / check.LOCALE).glob("*.po"):
			with self.subTest(po.name):
				self.assertEqual(check.template_keys(po), template)


class Parsing(unittest.TestCase):
	def test_reads_context_continuations_and_escapes(self):
		text = 'msgctxt "Label"\nmsgid "Say \\"hi\\""\n"\\n there"\nmsgstr "Dis\\tbonjour"\n'
		[message] = check.parse_po(text)
		self.assertEqual(message.msgctxt, "Label")
		self.assertEqual(message.msgid, 'Say "hi"\n there')
		self.assertEqual(message.msgstr, "Dis\tbonjour")

	def test_reads_messages_without_blank_lines_between_them(self):
		messages = check.parse_po('msgid "a"\nmsgstr "b"\n#: x.py:1\nmsgid "c"\nmsgstr "d"\n')
		self.assertEqual([(m.msgid, m.msgstr) for m in messages], [("a", "b"), ("c", "d")])

	def test_refuses_broken_syntax(self):
		for text in (
			'msgid "a"\n',
			'msgstr "a"\n',
			'msgid "a"\nmsgid "b"\nmsgstr ""\n',
			"msgid a\nmsgstr b\n",
		):
			with self.subTest(text), self.assertRaises(ValueError):
				check.parse_po(text)


class Translations(unittest.TestCase):
	def test_a_faithful_translation_passes(self):
		self.assertEqual(
			check.translation_problems("Machine {0} at {site}<br>", "Machine {0} à {site}<br>"), []
		)
		self.assertEqual(check.translation_problems("{0} of {1}", "{1} の {0}"), [])

	def test_an_empty_translation_passes(self):
		self.assertEqual(check.translation_problems("Machine {0}", ""), [])

	def test_an_unknown_field_is_dropped_by_frappe(self):
		problems = check.translation_problems("Machine {0}", "Machine {1}")
		self.assertTrue(any("fuzzy" in p for p in problems))

	def test_a_lost_field_is_caught(self):
		self.assertTrue(check.translation_problems("Machine {0} at {1}", "Machine {0}"))

	def test_unbalanced_braces_are_caught(self):
		self.assertTrue(check.translation_problems("Machine {0}", "Machine {0"))

	def test_escaped_braces_must_stay_escaped(self):
		self.assertEqual(check.translation_problems("Use {{name}}", "Utiliser {{name}}"), [])
		self.assertTrue(check.translation_problems("Use {{name}}", "Utiliser {name}"))

	def test_markup_and_placeholders_must_stay(self):
		self.assertTrue(check.translation_problems("Run <path> now", "Lancer chemin maintenant"))
		self.assertTrue(check.translation_problems("One<br>Two", "Un Deux"))

	def test_edge_spaces_must_stay(self):
		self.assertTrue(check.translation_problems(" at {0}", "à {0}"))
		self.assertTrue(check.translation_problems("Total: ", "Total :"))


class Catalogs(unittest.TestCase):
	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self.tmp.cleanup)
		self.locale = Path(self.tmp.name)
		(self.locale / check.TEMPLATE).write_text(TEMPLATE + BODY.format(text=""), encoding="utf-8")

	def write(self, name, text):
		(self.locale / name).write_text(text, encoding="utf-8")

	def test_a_matching_language_passes(self):
		self.write("fr.po", HEADER.format(lang="fr") + BODY.format(text="Machine {0} arrêtée"))
		self.assertEqual(check.check(self.locale), [])

	def test_a_regional_language_matches_its_file_name(self):
		self.write("pt_BR.po", HEADER.format(lang="pt_BR") + BODY.format(text="Máquina {0} parada"))
		self.assertEqual(check.check(self.locale), [])

	def test_the_header_names_the_language(self):
		self.write("fr.po", HEADER.format(lang="de") + BODY.format(text=""))
		self.assertTrue(any("Language must be fr" in e for e in check.check(self.locale)))

	def test_a_missing_message_is_caught(self):
		self.write("fr.po", HEADER.format(lang="fr") + 'msgid "Machine {0} stopped"\nmsgstr ""\n')
		self.assertTrue(any("missing 'Line'" in e for e in check.check(self.locale)))

	def test_an_extra_message_is_caught(self):
		self.write("fr.po", HEADER.format(lang="fr") + BODY.format(text="") + '\nmsgid "Extra"\nmsgstr ""\n')
		self.assertTrue(any("'Extra' is not in" in e for e in check.check(self.locale)))

	def test_a_repeated_message_is_caught(self):
		body = BODY.format(text="")
		self.write("fr.po", HEADER.format(lang="fr") + body + "\n" + body)
		self.assertTrue(any("repeats line" in e for e in check.check(self.locale)))

	def test_a_bad_translation_is_reported_with_its_line(self):
		self.write("fr.po", HEADER.format(lang="fr") + BODY.format(text="Machine {1} arrêtée"))
		errors = check.check(self.locale)
		self.assertTrue(any("fr.po:6:" in e and "fuzzy" in e for e in errors), errors)

	def test_a_fuzzy_translation_is_caught(self):
		body = BODY.format(text="Machine {0} arrêtée").replace(
			'msgid "Machine', '#, fuzzy\nmsgid "Machine', 1
		)
		self.write("fr.po", HEADER.format(lang="fr") + body)
		self.assertTrue(any("marked fuzzy" in e for e in check.check(self.locale)))

	def test_a_fuzzy_header_or_empty_entry_passes(self):
		header = "#, fuzzy\n" + HEADER.format(lang="fr")
		body = BODY.format(text="").replace('msgid "Machine', '#, fuzzy\nmsgid "Machine', 1)
		self.write("fr.po", header + body)
		self.assertEqual(check.check(self.locale), [])

	def test_the_charset_may_be_lower_case(self):
		header = HEADER.format(lang="fr").replace("charset=UTF-8", "charset=utf-8")
		self.write("fr.po", header + BODY.format(text=""))
		self.assertEqual(check.check(self.locale), [])

	def test_a_language_without_the_template_is_caught(self):
		(self.locale / check.TEMPLATE).unlink()
		self.write("fr.po", HEADER.format(lang="fr") + BODY.format(text=""))
		self.assertTrue(any("main.pot: missing" in e for e in check.check(self.locale)))

	def test_the_template_holds_no_translations(self):
		self.write(check.TEMPLATE, TEMPLATE + BODY.format(text="Machine {0}"))
		self.assertTrue(any("holds a translation" in e for e in check.check(self.locale)))


if __name__ == "__main__":
	unittest.main()
