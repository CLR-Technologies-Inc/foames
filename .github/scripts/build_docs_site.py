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


"""Build the docs.foames.ai source tree from the wiki pages in docs/wiki.

The wiki pages stay the single source. This script turns them into a Zensical project:

- each page gets a folder by its Diátaxis kind and a short address
  (``How-to-Connect-ERPNext`` becomes ``how-to/connect-erpnext/``),
- wiki links (``[[Text|Page]]`` and ``[text](Page#anchor)``) become relative Markdown links,
- pages without a top heading get one,
- the navigation comes from ``_Sidebar.md``, with any page the sidebar leaves out
  added at the end of its section,
- ``docs/site/zensical.toml`` is copied with the navigation written into it,
- ``docs/site/assets`` is copied to ``assets/`` and the files in ``docs/site/root`` to the site root.

Run from the repository root, then build with Zensical:

    python .github/scripts/build_docs_site.py
    zensical build --clean --strict -f docs/site/_build/zensical.toml

The script uses the standard library only and fails on a link to a page that does not exist.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WIKI = REPO / "docs/wiki"
TEMPLATE = REPO / "docs/site/zensical.toml"
ASSETS = REPO / "docs/site/assets"
ROOT_FILES = REPO / "docs/site/root"
OUT = REPO / "docs/site/_build"

# Wiki files that are not pages of their own.
SKIP = {"README.md", "_Sidebar.md", "_Footer.md"}

# Page name prefix -> (site folder, section index page, section label).
SECTIONS = (
	("Tutorial-", "tutorials", "Tutorials", "Tutorials"),
	("How-to-", "how-to", "How-to-guides", "How-to guides"),
	("Reference-", "reference", "Reference", "Reference"),
	("Explanation-", "explanation", "Explanation", "Explanation"),
)
INDEX_PAGES = {index: folder for _, folder, index, _ in SECTIONS}
HOME = "Home"
HOME_TITLE = "FoaMES documentation"

WIKI_LINK = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
MD_LINK = re.compile(r"(?<!!)\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\(([^()\s]+)\)")
INLINE_CODE = re.compile(r"(`+)(?:(?!\1).)+?\1")
FENCE = re.compile(r"^\s*(```|~~~)")
HEADING_1 = re.compile(r"^#\s+\S")
SIDEBAR_ITEM = re.compile(r"^\s*(?:[-*]\s+)?(\*\*)?\[\[([^\]|]+)\|([^\]]+)\]\]")


class LinkError(ValueError):
	"""A wiki link points to a page that does not exist."""


def page_path(name: str) -> str:
	"""Return the site path (relative to docs_dir) for a wiki page name."""
	if name == HOME:
		return "index.md"
	if name in INDEX_PAGES:
		return f"{INDEX_PAGES[name]}/index.md"
	for prefix, folder, _, _ in SECTIONS:
		if name.startswith(prefix):
			return f"{folder}/{slug(name[len(prefix):])}.md"
	return f"{slug(name)}.md"


def slug(text: str) -> str:
	text = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
	return text or "page"


def wiki_target(target: str) -> str:
	"""GitHub wiki page names use hyphens where the link text has spaces."""
	return target.strip().replace(" ", "-")


def relative(from_path: str, to_path: str, anchor: str = "") -> str:
	rel = os.path.relpath(to_path, os.path.dirname(from_path) or ".").replace(os.sep, "/")
	return rel + (f"#{anchor}" if anchor else "")


def convert_links(text: str, current: str, pages: dict[str, str]) -> str:
	"""Rewrite wiki links in ``text`` outside code, for the page at site path ``current``."""

	def resolve(target: str) -> str:
		name, _, anchor = target.partition("#")
		name = wiki_target(name)
		if name not in pages:
			raise LinkError(f"{current}: link to unknown wiki page {name!r}")
		return relative(current, pages[name], anchor)

	def wiki(match: re.Match[str]) -> str:
		first, second = match.group(1), match.group(2)
		label, target = (first, second) if second else (first, first)
		return f"[{label}]({resolve(target)})"

	def markdown(match: re.Match[str]) -> str:
		label, target = match.group(1), match.group(2)
		if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith(("#", "/", ".")):
			return match.group(0)
		name = wiki_target(target.partition("#")[0])
		if name.endswith(".md") or "/" in name:
			return match.group(0)
		return f"[{label}]({resolve(target)})"

	def outside_code(line: str) -> str:
		parts, last = [], 0
		for code in INLINE_CODE.finditer(line):
			parts.append(MD_LINK.sub(markdown, WIKI_LINK.sub(wiki, line[last:code.start()])))
			parts.append(code.group(0))
			last = code.end()
		parts.append(MD_LINK.sub(markdown, WIKI_LINK.sub(wiki, line[last:])))
		return "".join(parts)

	out, fenced = [], None
	for line in text.splitlines(keepends=True):
		fence = FENCE.match(line)
		if fenced:
			out.append(line)
			if fence and fence.group(1) == fenced:
				fenced = None
			continue
		if fence:
			fenced = fence.group(1)
			out.append(line)
			continue
		out.append(outside_code(line))
	return "".join(out)


def has_heading(text: str) -> bool:
	fenced = False
	for line in text.splitlines():
		if FENCE.match(line):
			fenced = not fenced
		elif not fenced and HEADING_1.match(line):
			return True
	return False


@dataclass
class Section:
	label: str
	index: str | None = None
	pages: list[tuple[str, str]] = field(default_factory=list)


def parse_sidebar(text: str) -> list[Section | tuple[str, str]]:
	"""Read _Sidebar.md into top-level pages and sections, in order."""
	nav: list[Section | tuple[str, str]] = []
	current: Section | None = None
	for line in text.splitlines():
		match = SIDEBAR_ITEM.match(line)
		if not match:
			continue
		bold, label, target = match.group(1), match.group(2).strip(), wiki_target(match.group(3))
		if bold:
			if target in INDEX_PAGES:
				current = Section(label=label, index=target)
				nav.append(current)
			else:
				current = None
				nav.append((label, target))
		elif current is not None:
			current.pages.append((label, target))
		else:
			nav.append((label, target))
	return nav


def default_label(name: str) -> str:
	for prefix, _, _, _ in SECTIONS:
		if name.startswith(prefix):
			name = name[len(prefix):]
			break
	return name.replace("-", " ")


def page_title(name: str, label: str) -> str:
	if name == HOME:
		return HOME_TITLE
	if name.startswith("Tutorial-"):
		match = re.match(r"^(\d+)\.\s*(.+)$", label)
		return f"Tutorial {match.group(1)}: {match.group(2)}" if match else label
	if name.startswith("How-to-") and name not in INDEX_PAGES:
		return f"How to {label[:1].lower()}{label[1:]}"
	return label


def complete_nav(nav: list[Section | tuple[str, str]], names: list[str]) -> list[Section | tuple[str, str]]:
	"""Add every page the sidebar leaves out, so each page has a place in the navigation."""
	listed = set()
	for item in nav:
		if isinstance(item, Section):
			listed.update([item.index] if item.index else [])
			listed.update(target for _, target in item.pages)
		else:
			listed.add(item[1])
	sections = {item.index: item for item in nav if isinstance(item, Section)}
	for _, _, index, label in SECTIONS:
		if index not in sections and index in names:
			sections[index] = Section(label=label, index=index)
			nav.append(sections[index])
	for name in sorted(set(names) - listed):
		section = next((sections[index] for prefix, _, index, _ in SECTIONS if name.startswith(prefix) and index in sections), None)
		if section is not None:
			section.pages.append((default_label(name), name))
		else:
			nav.append((default_label(name), name))
	return nav


def toml_nav(nav: list[Section | tuple[str, str]], pages: dict[str, str]) -> str:
	def entry(label: str, name: str) -> str:
		return f"{{ {json.dumps(label)} = {json.dumps(pages[name])} }}"

	lines = ["nav = ["]
	for item in nav:
		if isinstance(item, Section):
			lines.append(f"  {{ {json.dumps(item.label)} = [")
			if item.index:
				lines.append(f"    {json.dumps(pages[item.index])},")
			lines.extend(f"    {entry(label, name)}," for label, name in item.pages)
			lines.append("  ] },")
		else:
			lines.append(f"  {entry(*item)},")
	lines.append("]")
	return "\n".join(lines)


def build(wiki: Path, template: Path, assets: Path, out: Path, root_files: Path | None = None) -> dict[str, str]:
	names = sorted(p.stem for p in wiki.glob("*.md") if p.name not in SKIP)
	pages = {name: page_path(name) for name in names}
	clashes = {path for path in pages.values() if list(pages.values()).count(path) > 1}
	if clashes:
		raise ValueError(f"two wiki pages map to the same site path: {sorted(clashes)}")

	sidebar = wiki / "_Sidebar.md"
	nav = parse_sidebar(sidebar.read_text(encoding="utf-8")) if sidebar.exists() else []
	for item in nav:
		targets = ([item.index] if item.index else []) + [t for _, t in item.pages] if isinstance(item, Section) else [item[1]]
		missing = [t for t in targets if t not in pages]
		if missing:
			raise LinkError(f"_Sidebar.md: link to unknown wiki page {missing[0]!r}")
	nav = complete_nav(nav, names)
	labels = {HOME: HOME_TITLE}
	for item in nav:
		if isinstance(item, Section):
			if item.index:
				labels[item.index] = item.label
			labels.update({name: label for label, name in item.pages})
		else:
			labels[item[1]] = item[0]

	if out.exists():
		if any(out.iterdir()) and not (out / "zensical.toml").exists():
			raise ValueError(f"{out} is not empty and was not made by this script; choose another --out")
		shutil.rmtree(out)
	docs = out / "docs"
	for name in names:
		text = (wiki / f"{name}.md").read_text(encoding="utf-8")
		text = convert_links(text, pages[name], pages)
		if not has_heading(text):
			text = f"# {page_title(name, labels.get(name, default_label(name)))}\n\n{text}"
		target = docs / pages[name]
		target.parent.mkdir(parents=True, exist_ok=True)
		target.write_text(text, encoding="utf-8")
	if assets.is_dir():
		shutil.copytree(assets, docs / "assets")
	# Files served from the site root, such as favicon.ico and apple-touch-icon.png.
	if root_files is not None and root_files.is_dir():
		for item in root_files.iterdir():
			if item.is_file():
				shutil.copy2(item, docs / item.name)

	config = template.read_text(encoding="utf-8")
	if not re.search(r"^\[project\]\s*$", config, re.M):
		raise ValueError(f"{template}: no [project] table")
	config = re.sub(r"^\[project\]\s*$", lambda m: f"{m.group(0)}\n{toml_nav(nav, pages)}\n", config, count=1, flags=re.M)
	(out / "zensical.toml").write_text(config, encoding="utf-8")
	return pages


def main() -> int:
	"""Build from the fixed repository paths; the script takes no path arguments."""
	try:
		pages = build(WIKI, TEMPLATE, ASSETS, OUT, ROOT_FILES)
	except (LinkError, ValueError) as error:
		print(f"error: {error}", file=sys.stderr)
		return 1
	print(f"Wrote {len(pages)} pages and zensical.toml to {OUT.relative_to(REPO)}")
	return 0

if __name__ == "__main__":
	sys.exit(main())
