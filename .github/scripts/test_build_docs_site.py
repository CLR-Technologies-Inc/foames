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


"""Tests for build_docs_site.py: the real wiki builds, and links, titles and navigation come out right.

Run from the repository root:

    python -m unittest discover -s .github/scripts -p "test_*.py" -v
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_docs_site as site

REPO = Path(__file__).resolve().parents[2]

PAGES = {
	"Home": "index.md",
	"How-to-guides": "how-to/index.md",
	"How-to-Connect-ERPNext": "how-to/connect-erpnext.md",
	"Reference-HTTP-API": "reference/http-api.md",
	"Upcoming-features": "upcoming-features.md",
}


class PagePathTest(unittest.TestCase):
	def test_paths_by_kind(self) -> None:
		self.assertEqual(site.page_path("Home"), "index.md")
		self.assertEqual(site.page_path("Tutorials"), "tutorials/index.md")
		self.assertEqual(site.page_path("Tutorial-1-Install-FoaMES"), "tutorials/1-install-foames.md")
		self.assertEqual(site.page_path("How-to-Connect-SAP-S4HANA"), "how-to/connect-sap-s4hana.md")
		self.assertEqual(site.page_path("Explanation-Why-Apache-2.0"), "explanation/why-apache-2-0.md")
		self.assertEqual(site.page_path("Upcoming-features"), "upcoming-features.md")


class ConvertLinksTest(unittest.TestCase):
	def convert(self, text: str, current: str = "how-to/connect-erpnext.md") -> str:
		return site.convert_links(text, current, PAGES)

	def test_wiki_link_with_label(self) -> None:
		self.assertEqual(self.convert("See [[the API|Reference-HTTP-API]]."), "See [the API](../reference/http-api.md).")

	def test_wiki_link_without_label(self) -> None:
		self.assertEqual(self.convert("[[Upcoming features]]"), "[Upcoming features](../upcoming-features.md)")

	def test_markdown_link_keeps_anchor(self) -> None:
		self.assertEqual(self.convert("[API](Reference-HTTP-API#auth)"), "[API](../reference/http-api.md#auth)")

	def test_link_from_home(self) -> None:
		self.assertEqual(self.convert("[Guides](How-to-guides)", "index.md"), "[Guides](how-to/index.md)")

	def test_other_links_unchanged(self) -> None:
		for text in (
			"[site](https://frappe.io)",
			"[here](#checking-a-site)",
			"[docs](../docs/oee.md)",
			"[mail](mailto:someone@example.com)",
			"![diagram](image.png)",
		):
			self.assertEqual(self.convert(text), text)

	def test_code_is_left_alone(self) -> None:
		text = "Write `[x](Home)` or\n```\n[[Home|Home]]\n```\nthen [home](Home).\n"
		self.assertEqual(self.convert(text), "Write `[x](Home)` or\n```\n[[Home|Home]]\n```\nthen [home](../index.md).\n")

	def test_unknown_page_fails(self) -> None:
		with self.assertRaises(site.LinkError):
			self.convert("[gone](How-to-Missing-page)")


class SidebarTest(unittest.TestCase):
	SIDEBAR = (
		"**[[Home|Home]]**\n\n"
		"**[[How-to guides|How-to-guides]]** (do)\n"
		"- [[Connect ERPNext|How-to-Connect-ERPNext]]\n\n"
		"**[[Upcoming features|Upcoming-features]]**\n"
	)

	def test_parse_and_complete(self) -> None:
		nav = site.parse_sidebar(self.SIDEBAR)
		nav = site.complete_nav(nav, sorted(PAGES))
		self.assertEqual(nav[0], ("Home", "Home"))
		guides = nav[1]
		self.assertIsInstance(guides, site.Section)
		self.assertEqual(guides.index, "How-to-guides")
		self.assertEqual(guides.pages, [("Connect ERPNext", "How-to-Connect-ERPNext")])
		self.assertEqual(nav[2], ("Upcoming features", "Upcoming-features"))
		# The sidebar leaves out the reference page, so it is added at the end.
		self.assertIn(("HTTP API", "Reference-HTTP-API"), nav)

	def test_titles(self) -> None:
		self.assertEqual(site.page_title("How-to-Connect-ERPNext", "Connect ERPNext"), "How to connect ERPNext")
		self.assertEqual(site.page_title("Tutorial-2-X", "2. Your first machine"), "Tutorial 2: Your first machine")
		self.assertEqual(site.page_title("Home", "Home"), site.HOME_TITLE)


class BuildTest(unittest.TestCase):
	def test_real_wiki_builds(self) -> None:
		with tempfile.TemporaryDirectory() as tmp:
			out = Path(tmp) / "build"
			pages = site.build(REPO / "docs/wiki", REPO / "docs/site/zensical.toml", REPO / "docs/site/assets", out, REPO / "docs/site/root")
			config = (out / "zensical.toml").read_text(encoding="utf-8")
			self.assertTrue(config.splitlines()[0].startswith("#"))
			self.assertIn('nav = [\n  { "Home" = "index.md" },', config)
			for path in pages.values():
				self.assertIn(f'"{path}"', config)
				text = (out / "docs" / path).read_text(encoding="utf-8")
				self.assertTrue(site.has_heading(text), path)
				self.assertNotIn("[[", text.replace("`[[", ""), path)
			self.assertTrue((out / "docs/assets/foames.css").exists())
			self.assertTrue((out / "docs/assets/brand/logo-light.svg").exists())
			self.assertTrue((out / "docs/favicon.ico").exists())
			self.assertTrue((out / "docs/apple-touch-icon.png").exists())

	def test_refuses_to_clear_a_foreign_folder(self) -> None:
		with tempfile.TemporaryDirectory() as tmp:
			(Path(tmp) / "keep.txt").write_text("x", encoding="utf-8")
			with self.assertRaises(ValueError):
				site.build(REPO / "docs/wiki", REPO / "docs/site/zensical.toml", REPO / "docs/site/assets", Path(tmp))


if __name__ == "__main__":
	unittest.main()
