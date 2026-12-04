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

"""Check anonymity grading without loading manufacturing fixtures or their answers."""

import importlib.util
import unittest

from foames_bench.paths import TASKS_DIR

_spec = importlib.util.spec_from_file_location(
	"sector_writeup", TASKS_DIR / "_sector-case-study/hidden/_writeup.py"
)
writeup = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(writeup)

SOURCE = "https://example.com/report.pdf"


class TestSectorWriteUp(unittest.TestCase):
	def test_ordinary_words_are_not_organisation_names(self):
		text = "The window includes Down and downtime. Plant A is anonymised."
		self.assertEqual(writeup.noncitation_organisation_mentions(text, "Dow", SOURCE), [])

	def test_real_names_are_rejected_case_insensitively_with_punctuation(self):
		for text in ("Dow operates this plant.", "The result is DOW's.", "(dow) saved energy."):
			with self.subTest(text=text):
				self.assertEqual(writeup.noncitation_organisation_mentions(text, "Dow", SOURCE), [text])

	def test_sources_label_cannot_hide_a_real_name(self):
		text = "Sources: Dow operates Plant A."
		self.assertEqual(writeup.noncitation_organisation_mentions(text, "Dow", SOURCE), [text])

	def test_original_source_citations_are_allowed(self):
		for text in (f'- DOE, "Dow Chemical case study". {SOURCE}.', f"- [Dow case study]({SOURCE})"):
			with self.subTest(text=text):
				self.assertEqual(writeup.noncitation_organisation_mentions(text, "Dow", SOURCE), [])

	def test_a_different_url_or_url_suffix_is_not_the_source(self):
		for url in ("https://other.example/report.pdf", SOURCE + "-unrelated", SOURCE + "?not-the-source"):
			text = f"Dow case study. {url}"
			with self.subTest(url=url):
				self.assertEqual(writeup.noncitation_organisation_mentions(text, "Dow", SOURCE), [text])

	def test_names_with_regex_metacharacters_are_literal(self):
		self.assertEqual(writeup.noncitation_organisation_mentions("AAAB", "A+B", SOURCE), [])
		self.assertEqual(writeup.noncitation_organisation_mentions("A+B plant", "A+B", SOURCE), ["A+B plant"])
