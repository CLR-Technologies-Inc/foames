"""A strict reader for the YAML subset that task.yaml and manifest.yaml files use.

The suite runs on the Python standard library alone, so it cannot assume PyYAML. The files in
this suite keep to a small, regular part of YAML, and this module reads exactly that part:

- block mappings (``key: value``) and block sequences (``- item``), nested by indentation
  with spaces;
- plain, single-quoted and double-quoted scalars, with ``null``, ``true``/``false``, integers
  and floats resolved as YAML 1.2 core does;
- flow mappings ``{a: 1, b: [x, y]}`` and flow sequences ``[x, y]``;
- block scalars ``|`` and ``>`` with the ``-`` and ``+`` chomping indicators;
- ``#`` comments.

Anything else (anchors, aliases, tags, multi-document streams, complex keys) raises
``YamlSubsetError`` with the line number, so a file never parses differently here than in a
full YAML library. When PyYAML is installed, the test suite checks that both read every file in
the suite to the same value.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

__all__ = ["YamlSubsetError", "load", "loads"]


class YamlSubsetError(ValueError):
    """The text uses YAML that this reader does not accept."""


_INT = re.compile(r"^[-+]?(0|[1-9][0-9]*)$")
_FLOAT = re.compile(r"^[-+]?(\.[0-9]+|[0-9]+(\.[0-9]*)?)([eE][-+]?[0-9]+)?$")
_KEY = re.compile(r"^([A-Za-z0-9_][A-Za-z0-9_.\-/@]*|\"[^\"]*\"|'[^']*')\s*:(\s|$)")


def _strip_comment(text: str) -> str:
    """Remove a trailing comment that is outside quotes."""
    out = []
    quote = None
    prev = " "
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            out.append(ch)
            if quote == "'" and ch == "'" and i + 1 < len(text) and text[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            if quote == '"' and ch == "\\" and i + 1 < len(text):
                out.append(text[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
        else:
            if ch == "#" and prev in " \t":
                break
            if ch in "'\"" and prev in " \t[{,:":
                quote = ch
            out.append(ch)
        prev = ch
        i += 1
    return "".join(out).rstrip()


def _scalar(token: str, lineno: int) -> Any:
    token = token.strip()
    if token == "":
        return None
    if token[0] in "&*!|>%@`":
        raise YamlSubsetError(f"line {lineno}: unsupported YAML construct {token[:20]!r}")
    if token[0] == '"':
        if len(token) < 2 or token[-1] != '"':
            raise YamlSubsetError(f"line {lineno}: unterminated double-quoted string")
        body = token[1:-1]
        try:
            return body.encode("latin-1", "backslashreplace").decode("unicode_escape").encode(
                "latin-1", "backslashreplace"
            ).decode("utf-8", "surrogatepass") if "\\" in body else body
        except UnicodeError as exc:  # pragma: no cover - defensive
            raise YamlSubsetError(f"line {lineno}: bad escape in {token!r}") from exc
    if token[0] == "'":
        if len(token) < 2 or token[-1] != "'":
            raise YamlSubsetError(f"line {lineno}: unterminated single-quoted string")
        return token[1:-1].replace("''", "'")
    if token[0] in "[{":
        value, rest = _flow(token, 0, lineno)
        if token[rest:].strip():
            raise YamlSubsetError(f"line {lineno}: text after a flow collection")
        return value
    low = token.lower()
    if low in ("null", "~"):
        return None
    if token in ("true", "True", "TRUE"):
        return True
    if token in ("false", "False", "FALSE"):
        return False
    if _INT.match(token):
        return int(token)
    if _FLOAT.match(token) and any(c.isdigit() for c in token):
        return float(token)
    if low in (".inf", "+.inf"):
        return float("inf")
    if low == "-.inf":
        return float("-inf")
    if low == ".nan":
        return float("nan")
    if ": " in token or token.endswith(":"):
        raise YamlSubsetError(f"line {lineno}: plain scalar contains ': ' (quote it): {token!r}")
    return token


def _flow(text: str, i: int, lineno: int) -> tuple[Any, int]:
    """Parse a flow collection or scalar starting at text[i]; return (value, next index)."""
    n = len(text)
    while i < n and text[i] == " ":
        i += 1
    if i >= n:
        raise YamlSubsetError(f"line {lineno}: unexpected end of flow collection")
    ch = text[i]
    if ch == "[":
        items: list[Any] = []
        i += 1
        while True:
            while i < n and text[i] == " ":
                i += 1
            if i < n and text[i] == "]":
                return items, i + 1
            value, i = _flow(text, i, lineno)
            items.append(value)
            while i < n and text[i] == " ":
                i += 1
            if i < n and text[i] == ",":
                i += 1
                continue
            if i < n and text[i] == "]":
                return items, i + 1
            raise YamlSubsetError(f"line {lineno}: expected ',' or ']' in flow sequence")
    if ch == "{":
        mapping: dict[str, Any] = {}
        i += 1
        while True:
            while i < n and text[i] == " ":
                i += 1
            if i < n and text[i] == "}":
                return mapping, i + 1
            key, i = _flow_scalar(text, i, lineno, stop=":")
            if i >= n or text[i] != ":":
                raise YamlSubsetError(f"line {lineno}: expected ':' in flow mapping")
            i += 1
            value, i = _flow(text, i, lineno)
            if not isinstance(key, str):
                key = str(key)
            if key in mapping:
                raise YamlSubsetError(f"line {lineno}: duplicate key {key!r}")
            mapping[key] = value
            while i < n and text[i] == " ":
                i += 1
            if i < n and text[i] == ",":
                i += 1
                continue
            if i < n and text[i] == "}":
                return mapping, i + 1
            raise YamlSubsetError(f"line {lineno}: expected ',' or '}}' in flow mapping")
    return _flow_scalar(text, i, lineno, stop=",]}")


def _flow_scalar(text: str, i: int, lineno: int, stop: str) -> tuple[Any, int]:
    n = len(text)
    if text[i] in "'\"":
        quote = text[i]
        j = i + 1
        while j < n:
            if text[j] == "\\" and quote == '"':
                j += 2
                continue
            if text[j] == quote:
                if quote == "'" and j + 1 < n and text[j + 1] == "'":
                    j += 2
                    continue
                break
            j += 1
        if j >= n:
            raise YamlSubsetError(f"line {lineno}: unterminated string in flow collection")
        return _scalar(text[i : j + 1], lineno), j + 1
    j = i
    while j < n and text[j] not in stop:
        if text[j] in "[{":
            raise YamlSubsetError(f"line {lineno}: nested collection used as a key or bare value")
        j += 1
    return _scalar(text[i:j], lineno), j


class _Lines:
    def __init__(self, text: str):
        self.raw = text.splitlines()
        self.items: list[tuple[int, int, str]] = []  # (lineno, indent, content)
        for idx, line in enumerate(self.raw, start=1):
            if "\t" in line[: len(line) - len(line.lstrip())]:
                raise YamlSubsetError(f"line {idx}: tab used for indentation")
            stripped = _strip_comment(line)
            if not stripped.strip():
                continue
            if stripped.strip() in ("---", "..."):
                if self.items:
                    raise YamlSubsetError(f"line {idx}: multiple documents are not supported")
                continue
            indent = len(stripped) - len(stripped.lstrip(" "))
            self.items.append((idx, indent, stripped.strip()))
        self.pos = 0

    def peek(self):
        return self.items[self.pos] if self.pos < len(self.items) else None


def _block_scalar(lines: _Lines, header: str, parent_indent: int, lineno: int) -> str:
    style = header[0]
    chomp = header[1:].strip()
    if chomp not in ("", "-", "+"):
        raise YamlSubsetError(f"line {lineno}: unsupported block scalar header {header!r}")
    raw = lines.raw
    body: list[str] = []
    # Collect raw lines after `lineno` with indentation greater than parent_indent.
    idx = lineno  # raw index of the next line (0-based == lineno)
    block_indent = None
    while idx < len(raw):
        line = raw[idx]
        if line.strip() == "":
            body.append("")
            idx += 1
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent <= parent_indent:
            break
        if block_indent is None:
            block_indent = indent
        if indent < block_indent:
            break
        body.append(line[block_indent:])
        idx += 1
    # Advance the logical line cursor past the consumed raw lines.
    while lines.peek() is not None and lines.peek()[0] <= idx:
        lines.pos += 1
    while body and body[-1] == "" and chomp != "+":
        body.pop()
    if style == "|":
        text = "\n".join(body)
    else:
        paragraphs: list[str] = []
        current: list[str] = []
        for line in body:
            if line == "":
                paragraphs.append(" ".join(current))
                current = []
            else:
                current.append(line)
        paragraphs.append(" ".join(current))
        text = "\n".join(p for p in paragraphs) if len(paragraphs) > 1 else paragraphs[0]
    if chomp == "-":
        return text
    return text + "\n" if text else text


def _split_key(content: str, lineno: int) -> tuple[str, str] | None:
    m = _KEY.match(content)
    if not m:
        return None
    key = m.group(1)
    if key[0] in "'\"":
        key = _scalar(key, lineno)
    rest = content[m.end(1) :].lstrip()
    assert rest.startswith(":")
    return key, rest[1:].strip()


def _parse_value(lines: _Lines, rest: str, indent: int, lineno: int) -> Any:
    if rest.startswith(("|", ">")):
        return _block_scalar(lines, rest, indent, lineno)
    if rest == "":
        nxt = lines.peek()
        if nxt is None or nxt[1] < indent or (nxt[1] == indent and not nxt[2].startswith("- ") and nxt[2] != "-"):
            return None
        if nxt[1] == indent:
            return _parse_block(lines, indent)
        return _parse_block(lines, nxt[1])
    return _scalar(rest, lineno)


def _parse_block(lines: _Lines, indent: int) -> Any:
    first = lines.peek()
    if first is None:
        return None
    if first[2] == "-" or first[2].startswith("- "):
        return _parse_seq(lines, indent)
    return _parse_map(lines, indent)


def _parse_seq(lines: _Lines, indent: int) -> list[Any]:
    out: list[Any] = []
    while True:
        cur = lines.peek()
        if cur is None or cur[1] < indent:
            return out
        lineno, ind, content = cur
        if ind > indent:
            raise YamlSubsetError(f"line {lineno}: unexpected indentation")
        if not (content == "-" or content.startswith("- ")):
            return out
        lines.pos += 1
        rest = content[1:].strip()
        if rest == "":
            nxt = lines.peek()
            if nxt is None or nxt[1] <= indent:
                out.append(None)
            else:
                out.append(_parse_block(lines, nxt[1]))
            continue
        kv = _split_key(rest, lineno)
        if kv is not None and not rest.startswith(("{", "[")):
            # A mapping whose first key sits on the dash line.
            item_indent = ind + 2 + (len(rest) - len(rest.lstrip()))
            lines.pos -= 1
            lines.items[lines.pos] = (lineno, item_indent, rest)
            out.append(_parse_map(lines, item_indent))
            continue
        if rest.startswith(("|", ">")):
            out.append(_block_scalar(lines, rest, ind, lineno))
            continue
        out.append(_scalar(rest, lineno))


def _parse_map(lines: _Lines, indent: int) -> dict[str, Any]:
    out: dict[str, Any] = {}
    while True:
        cur = lines.peek()
        if cur is None or cur[1] < indent:
            return out
        lineno, ind, content = cur
        if ind > indent:
            raise YamlSubsetError(f"line {lineno}: unexpected indentation")
        if content == "-" or content.startswith("- "):
            return out
        kv = _split_key(content, lineno)
        if kv is None:
            raise YamlSubsetError(f"line {lineno}: expected 'key: value', got {content[:40]!r}")
        key, rest = kv
        if key in out:
            raise YamlSubsetError(f"line {lineno}: duplicate key {key!r}")
        lines.pos += 1
        out[key] = _parse_value(lines, rest, ind, lineno)


def loads(text: str) -> Any:
    """Parse YAML-subset text and return the value."""
    lines = _Lines(text)
    first = lines.peek()
    if first is None:
        return None
    value = _parse_block(lines, first[1])
    rest = lines.peek()
    if rest is not None:
        raise YamlSubsetError(f"line {rest[0]}: unexpected content {rest[2][:40]!r}")
    return value


def load(path: str | Path) -> Any:
    """Read a YAML-subset file."""
    return loads(Path(path).read_text(encoding="utf-8"))
