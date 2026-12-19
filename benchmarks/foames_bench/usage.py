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

"""Token use and cost from an agent's own output.

The agent CLIs report usage in different shapes and change them between releases, so every parser
is tolerant: it returns what it can find and says where the number came from. `cost_source` is
"reported" when the agent printed a dollar figure, "estimated" when it was priced from token counts
with the prices in agents.json, and "unknown" otherwise. A run with unknown cost is still graded;
it is just left out of cost-per-success.
"""

import json
import math
import re
from dataclasses import asdict, dataclass


@dataclass
class Usage:
	input_tokens: int = 0
	output_tokens: int = 0
	cached_input_tokens: int = 0
	turns: int | None = None
	cost_usd: float | None = None
	cost_source: str = "unknown"

	def to_dict(self) -> dict:
		return asdict(self)


def _json_objects(text: str):
	"""Every JSON object in the text: the whole text if it is one, else one per line (JSONL)."""
	text = text.strip()
	if not text:
		return []
	try:
		value = json.loads(text)
		return value if isinstance(value, list) else [value]
	except ValueError:
		pass
	out = []
	for line in text.splitlines():
		line = line.strip()
		if line.startswith("{"):
			try:
				out.append(json.loads(line))
			except ValueError:
				continue
	return out


def _int(value) -> int:
	try:
		return int(value or 0)
	except (TypeError, ValueError, OverflowError):
		return 0


def parse_claude_json(text: str) -> Usage:
	"""`claude -p --output-format json` (one result object) or `stream-json` (JSONL ending in one)."""
	usage = Usage()
	for obj in _json_objects(text):
		if not isinstance(obj, dict) or obj.get("type") not in (None, "result"):
			continue
		u = obj.get("usage") or {}
		if u:
			usage.input_tokens = _int(u.get("input_tokens")) + _int(u.get("cache_creation_input_tokens"))
			usage.cached_input_tokens = _int(u.get("cache_read_input_tokens"))
			usage.output_tokens = _int(u.get("output_tokens"))
		if obj.get("num_turns") is not None:
			usage.turns = _int(obj.get("num_turns"))
		cost = obj.get("total_cost_usd", obj.get("cost_usd"))
		if cost is not None:
			usage.cost_usd, usage.cost_source = float(cost), "reported"
	return usage


def parse_codex_jsonl(text: str) -> Usage:
	"""Sum completed turns; Codex input includes the cached subset, counted separately here."""
	usage = Usage()
	turns = 0
	for obj in _json_objects(text):
		if not isinstance(obj, dict):
			continue
		if obj.get("type") != "turn.completed":
			continue
		turns += 1
		message = obj.get("msg") if isinstance(obj.get("msg"), dict) else {}
		u = obj.get("usage") or message.get("usage") or {}
		if not isinstance(u, dict):
			continue
		total_input = max(0, _int(u.get("input_tokens")))
		cached = min(total_input, max(0, _int(u.get("cached_input_tokens"))))
		usage.input_tokens += total_input - cached
		usage.cached_input_tokens += cached
		usage.output_tokens += max(0, _int(u.get("output_tokens")))
	usage.turns = turns or None
	return usage


def parse_gemini_json(text: str) -> Usage:
	"""`gemini -p ... --output-format json`: {"response", "stats": {"models": {name: {"tokens"}}}}."""
	usage = Usage()
	for obj in _json_objects(text):
		models = ((obj or {}).get("stats") or {}).get("models") or {}
		for stats in models.values():
			tokens = (stats or {}).get("tokens") or {}
			usage.input_tokens += _int(tokens.get("prompt"))
			usage.cached_input_tokens += _int(tokens.get("cached"))
			usage.output_tokens += _int(tokens.get("candidates")) + _int(tokens.get("thoughts"))
	return usage


def parse_generic(text: str) -> Usage:
	"""Any output that carries OpenAI- or Anthropic-style usage objects; the last one wins."""
	usage = Usage()
	for obj in _json_objects(text):
		u = (obj or {}).get("usage") if isinstance(obj, dict) else None
		if isinstance(u, dict):
			usage.input_tokens = _int(u.get("input_tokens") or u.get("prompt_tokens"))
			usage.output_tokens = _int(u.get("output_tokens") or u.get("completion_tokens"))
	return usage


_AIDER_TOKENS = re.compile(
	r"Tokens:\s*([\d.,]+)([km]?) sent(?:,\s*([\d.,]+)([km]?) cache write)?(?:,\s*([\d.,]+)([km]?) cache hit)?,\s*([\d.,]+)([km]?) received",
	re.IGNORECASE,
)
_AIDER_COST = re.compile(r"Cost:\s*\$([\d.]+) message,\s*\$([\d.]+) session", re.IGNORECASE)


def _count(number: str | None, suffix: str | None) -> int:
	if not number:
		return 0
	value = float(number.replace(",", ""))
	return round(value * {"k": 1_000, "m": 1_000_000}.get((suffix or "").lower(), 1))


def parse_aider_text(text: str) -> Usage:
	"""Aider's plain output: one "Tokens: 2.6k sent, 325 received. Cost: $0.0018 message, $0.0018
	session." line per model call. Aider rounds to the nearest hundred above 1,000 tokens, so the
	totals are approximate. The session cost is used only when aider knew the model's prices."""
	usage = Usage()
	calls = 0
	for m in _AIDER_TOKENS.finditer(text):
		calls += 1
		usage.input_tokens += _count(m.group(1), m.group(2)) + _count(m.group(3), m.group(4))
		usage.cached_input_tokens += _count(m.group(5), m.group(6))
		usage.output_tokens += _count(m.group(7), m.group(8))
	usage.turns = calls or None
	costs = _AIDER_COST.findall(text)
	if costs and float(costs[-1][1]) > 0:
		usage.cost_usd, usage.cost_source = float(costs[-1][1]), "reported"
	return usage


PARSERS = {
	"aider-text": parse_aider_text,
	"claude-json": parse_claude_json,
	"codex-jsonl": parse_codex_jsonl,
	"gemini-json": parse_gemini_json,
	"generic": parse_generic,
	"none": lambda text: Usage(),
}


def _tariff(prices: dict, counts: tuple) -> tuple[float, ...] | None:
	"""Per-million-token rates for (input, cached input, output), or None when the tariff cannot
	price these counts: a needed rate missing, a rate not a finite nonnegative number, or all zero."""
	rates = (
		prices.get("input_per_mtok"),
		prices.get("cached_input_per_mtok", prices.get("input_per_mtok")),
		prices.get("output_per_mtok"),
	)
	if any(count and rate is None for count, rate in zip(counts, rates, strict=True)):
		return None
	try:
		numeric = tuple(float(rate or 0) for rate in rates)
	except (TypeError, ValueError, OverflowError):
		return None
	if any(not math.isfinite(rate) or rate < 0 for rate in numeric) or not any(rate > 0 for rate in numeric):
		return None
	return numeric


def price(usage: Usage, prices: dict | None) -> Usage:
	"""Estimate from an explicit tariff; missing, invalid and all-zero placeholders stay unknown."""
	if usage.cost_usd is not None or not prices:
		return usage
	counts = (usage.input_tokens, usage.cached_input_tokens, usage.output_tokens)
	if not any(counts):
		return usage
	rates = _tariff(prices, counts)
	if rates is None:
		return usage
	cost = sum(count * rate for count, rate in zip(counts, rates, strict=True)) / 1_000_000
	usage.cost_usd, usage.cost_source = round(cost, 6), "estimated"
	return usage


def parse(parser: str, stdout: str, prices: dict | None = None) -> Usage:
	if parser not in PARSERS:
		raise ValueError(f"unknown usage parser {parser!r}; use one of {', '.join(PARSERS)}")
	return price(PARSERS[parser](stdout), prices)
