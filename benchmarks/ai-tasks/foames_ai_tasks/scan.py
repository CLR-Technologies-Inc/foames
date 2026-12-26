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

"""Secret and personal-data scan for task folders and generated datasets.

Every text file of a task folder and of its generated dataset (JSON lines, JSON, text, YAML,
Markdown, Python) is searched for credentials, private keys, e-mail addresses, phone numbers,
IP addresses, internal host names, URLs with embedded credentials, national identity and payment
card numbers, and honorific-plus-name patterns. A finding fails ``validate``.

A pattern scan finds the common cases and cannot prove absence. The data rules in the suite
README (synthetic data or redistributable public data, no customer data, no names) are the main
control; the scan is the check that runs every time.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

TEXT_SUFFIXES = {".jsonl", ".json", ".txt", ".yaml", ".yml", ".md", ".py", ".csv", ".obj", ".xyz"}

PATTERNS: list[tuple[str, re.Pattern]] = [
	("private key", re.compile(r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----")),
	("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
	("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
	("Slack token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
	("JSON web token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
	(
		"API key or password assignment",
		re.compile(
			r"(?i)\b(?:api[_-]?key|secret|passw(?:or)?d|token)\b\s*[:=]\s*['\"]?[A-Za-z0-9/+_\-]{12,}"
		),
	),
	("URL with credentials", re.compile(r"\b[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@")),
	("e-mail address", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")),
	("phone number", re.compile(r"(?<![\w-])(?:\+\d{1,3}[\s.-])?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?![\w-])")),
	(
		"IPv4 address",
		re.compile(r"(?<![\w.])(?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3}(?![\w.])"),
	),
	(
		"internal host name",
		re.compile(r"(?i)\b[a-z0-9-]+\.(?:local|lan|corp|internal|intranet|home\.arpa)\b"),
	),
	("US social security number", re.compile(r"(?<![\w-])\d{3}-\d{2}-\d{4}(?![\w-])")),
	("honorific and name", re.compile(r"\b(?:Mr|Mrs|Ms|Dr|Herr|Frau|Sr|Sra)\.? [A-Z][a-z]+")),
]
# Digits inside a longer word (a hex digest, an id) are left alone.
_CARD = re.compile(r"(?<![\w-])(?:\d[ -]?){12,18}\d(?![\w-])")
# Lines in this file and in its tests describe the patterns themselves.
ALLOW_FILES = {"scan.py", "test_scan.py"}


@dataclass
class Finding:
	path: str
	line: int
	kind: str
	text: str


def _luhn(digits: str) -> bool:
	total = 0
	for i, ch in enumerate(reversed(digits)):
		d = int(ch)
		if i % 2:
			d *= 2
			if d > 9:
				d -= 9
		total += d
	return total % 10 == 0


def scan_text(text: str, path: str = "<text>") -> list[Finding]:
	found = []
	for lineno, line in enumerate(text.splitlines(), start=1):
		for kind, pattern in PATTERNS:
			for m in pattern.finditer(line):
				found.append(Finding(path, lineno, kind, m.group(0)[:60]))
		for m in _CARD.finditer(line):
			digits = re.sub(r"\D", "", m.group(0))
			if 13 <= len(digits) <= 19 and _luhn(digits) and len(set(digits)) > 2:
				found.append(Finding(path, lineno, "payment card number", m.group(0)[:60]))
	return found


def scan_tree(root: Path, base: Path | None = None) -> list[Finding]:
	base = base or root
	found = []
	for p in sorted(Path(root).rglob("*")):
		if not p.is_file() or p.suffix.lower() not in TEXT_SUFFIXES or p.name in ALLOW_FILES:
			continue
		if "__pycache__" in p.parts:
			continue
		try:
			text = p.read_text(encoding="utf-8")
		except UnicodeDecodeError:
			continue
		found += scan_text(text, p.relative_to(base).as_posix())
	return found
