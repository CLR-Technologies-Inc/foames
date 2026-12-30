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

"""Check the gettext translation catalogs under foames/locale/.

Frappe reads an app's translations from `foames/locale/<language>.po`, compiled to MO files by
`bench compile-po-to-mo --app foames`. While compiling, Frappe marks a translation fuzzy, and
so drops it, when it names a format field the source text lacks. This check keeps every
catalog loadable and every translation in use:

- `main.pot` and each `<language>.po` parse, with a UTF-8 header that names the language, and
  every `.po` has `main.pot` beside it;
- no message (msgid and msgctxt) appears twice in one file, and no translation is marked fuzzy
  (Frappe skips fuzzy entries when it compiles);
- every `.po` holds exactly the messages of `main.pot`, so the languages stay in step;
- a translation keeps the source text's format fields (`{0}`, `{site}`), markup tags
  (`<br>`, `<b>`) and angle-bracket placeholders (`<path>`), and its leading and trailing
  spaces, so the formatted text and the page around it read as the source does.

Untranslated messages (an empty msgstr) are allowed: Frappe shows the source text for them.

Standard library only. Run from the repository root:

    python .github/scripts/check_locale.py
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from string import Formatter

LOCALE = Path("foames/locale")
TEMPLATE = "main.pot"

ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}
ESCAPE = re.compile(r"\\(.)")
KEYWORD = re.compile(r'^(msgctxt|msgid|msgstr)\s+"(.*)"\s*$')
CONTINUATION = re.compile(r'^"(.*)"\s*$')
# Literal braces and the fields between them, and angle-bracket tokens such as <br> or <path>.
BRACES = re.compile(r"\{\{|\}\}|\{[^{}]*\}")
ANGLES = re.compile(r"<[^<>\s][^<>]*>")


@dataclass
class Message:
	msgid: str
	msgstr: str
	msgctxt: str | None
	line: int
	flags: set[str] = field(default_factory=set)


def _unescape(text: str) -> str:
	return ESCAPE.sub(lambda m: ESCAPES.get(m.group(1), m.group(0)), text)


def parse_po(text: str) -> list[Message]:
	"""Parse a PO file into messages, header included (msgid ""). Raises ValueError on bad syntax."""
	messages: list[Message] = []
	current: dict[str, str] = {}
	flags: set[str] = set()
	start = 0
	key: str | None = None

	def flush() -> None:
		nonlocal current, flags, key
		if "msgid" in current:
			if "msgstr" not in current:
				raise ValueError(f"line {start}: msgid without msgstr")
			messages.append(
				Message(current["msgid"], current["msgstr"], current.get("msgctxt"), start, flags)
			)
		elif current:
			raise ValueError(f"line {start}: msgctxt without msgid")
		current, flags, key = {}, set(), None

	for number, raw in enumerate(text.splitlines(), 1):
		line = raw.strip()
		if not line:
			flush()
			continue
		if line.startswith("#,"):
			if "msgstr" in current:
				flush()
			flags |= {flag.strip() for flag in line[2:].split(",") if flag.strip()}
			continue
		if line.startswith("#"):
			if "msgstr" in current:
				flush()
			continue
		keyword = KEYWORD.match(line)
		if keyword:
			name, value = keyword.groups()
			if name == "msgstr" and "msgid" not in current:
				raise ValueError(f"line {number}: msgstr without msgid")
			if name in ("msgctxt", "msgid") and "msgstr" in current:
				flush()
			if name in current:
				raise ValueError(f"line {number}: {name} given twice")
			if not current:
				start = number
			current[name] = _unescape(value)
			key = name
			continue
		continuation = CONTINUATION.match(line)
		if continuation and key:
			current[key] += _unescape(continuation.group(1))
			continue
		raise ValueError(f"line {number}: cannot read {raw!r}")
	flush()
	return messages


def header_fields(messages: list[Message]) -> dict[str, str]:
	for message in messages:
		if message.msgid == "" and message.msgctxt is None:
			pairs = (line.split(":", 1) for line in message.msgstr.splitlines() if ":" in line)
			return {name.strip(): value.strip() for name, value in pairs}
	return {}


def format_fields(text: str) -> set[str]:
	"""The format fields Frappe compares when it compiles a catalog (frappe.gettext.translate)."""
	fields = [name for _, name, _, _ in Formatter().parse(text) if name is not None]
	auto = iter(range(len(fields)))
	names = [re.split(r"[.\[]", name, maxsplit=1)[0] for name in fields]
	return {name or str(next(auto)) for name in names if not name or name.isdigit() or name.isidentifier()}


def _edges(text: str) -> tuple[str, str]:
	return text[: len(text) - len(text.lstrip())], text[len(text.rstrip()) :]


def translation_problems(msgid: str, msgstr: str) -> list[str]:
	"""Why a translation would format or display differently from its source text."""
	if not msgstr:
		return []
	problems = []
	try:
		allowed = format_fields(msgid)
	except ValueError:
		allowed = None
	if allowed is not None:
		try:
			if format_fields(msgstr) - allowed:
				problems.append("names a format field the source lacks, so Frappe drops it as fuzzy")
		except ValueError:
			problems.append("has unbalanced braces, so Frappe drops it as fuzzy")
	if Counter(BRACES.findall(msgid)) != Counter(BRACES.findall(msgstr)):
		problems.append("changes the braces or format fields of the source")
	if Counter(ANGLES.findall(msgid)) != Counter(ANGLES.findall(msgstr)):
		problems.append("changes the markup or angle-bracket placeholders of the source")
	if _edges(msgid) != _edges(msgstr):
		problems.append("changes the leading or trailing spaces of the source")
	return problems


def check_file(path: Path, template: set[tuple[str | None, str]] | None) -> list[str]:
	errors: list[str] = []
	try:
		messages = parse_po(path.read_text(encoding="utf-8"))
	except (UnicodeDecodeError, ValueError) as exc:
		return [f"{path}: {exc}"]

	header = header_fields(messages)
	if "charset=utf-8" not in header.get("Content-Type", "").lower().replace(" ", ""):
		errors.append(f"{path}: the header must declare Content-Type: text/plain; charset=UTF-8")
	if path.suffix == ".po" and header.get("Language", "").replace("_", "-") != path.stem.replace("_", "-"):
		errors.append(f"{path}: the header's Language must be {path.stem}")

	seen: dict[tuple[str | None, str], int] = {}
	for message in messages:
		if message.msgid == "" and message.msgctxt is None:
			continue
		key = (message.msgctxt, message.msgid)
		if key in seen:
			errors.append(f"{path}:{message.line}: {message.msgid!r} repeats line {seen[key]}")
			continue
		seen[key] = message.line
		if path.suffix == ".pot" and message.msgstr:
			errors.append(f"{path}:{message.line}: the template holds a translation")
		if message.msgstr and "fuzzy" in message.flags:
			errors.append(
				f"{path}:{message.line}: the translation of {message.msgid!r} is marked fuzzy, so Frappe "
				"skips it: review it and remove the flag, or empty the msgstr"
			)
		for problem in translation_problems(message.msgid, message.msgstr):
			errors.append(f"{path}:{message.line}: the translation of {message.msgid!r} {problem}")

	if template is not None:
		keys = set(seen)
		for msgctxt, msgid in sorted(template - keys, key=str):
			errors.append(f"{path}: missing {msgid!r}" + (f" (context {msgctxt!r})" if msgctxt else ""))
		for msgctxt, msgid in sorted(keys - template, key=str):
			errors.append(
				f"{path}: {msgid!r} is not in {TEMPLATE}" + (f" (context {msgctxt!r})" if msgctxt else "")
			)
	return errors


def template_keys(path: Path) -> set[tuple[str | None, str]]:
	messages = parse_po(path.read_text(encoding="utf-8"))
	return {(m.msgctxt, m.msgid) for m in messages if not (m.msgid == "" and m.msgctxt is None)}


def check(locale: Path = LOCALE) -> list[str]:
	if not locale.is_dir():
		return []
	pot = locale / TEMPLATE
	errors: list[str] = []
	keys = None
	languages = sorted(locale.glob("*.po"))
	if pot.exists():
		errors += check_file(pot, None)
		if not errors:
			keys = template_keys(pot)
	elif languages:
		errors.append(f"{pot}: missing, so the languages cannot be compared with it")
	for po in languages:
		errors += check_file(po, keys)
	return errors


def main() -> int:
	errors = check()
	for error in errors:
		print(error)
	if errors:
		print(f"{len(errors)} problem(s) in {LOCALE}/")
		return 1
	print(f"{LOCALE}/: catalogs OK")
	return 0


if __name__ == "__main__":
	sys.exit(main())
