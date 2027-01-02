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

"""Free inference for visitor runs: which free source serves each vendor column right now, and the
allowances that keep every run inside the free plans.

Each vendor column (free.json) lists its free sources in order of preference: the vendor's own free
tier, then the vendor's open-weight models on free hosts. A source is offered only when

- its plan is `free` (a `trial` plan needs `allow_trial`, because trial terms usually cover testing
  only, and `local` means hardware the operator runs);
- its key and any `{VARIABLE}` in its base URL are set;
- the visitor's country is outside the source's `not_for_regions`;
- its model resolves today from the host's own model list (a `zero-price` guard also requires the
  listing to state a price of zero, so a paid model is never picked);
- its daily and per-minute allowances, and those of its `budget_group`, have room;
- it is not cooling down after the host refused a request.

So the model behind a column follows whatever is free at the time, and an answer always names the
model and host that produced it.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path

from foames_agent_stacks.http import Client, HttpError
from foames_agent_stacks.providers import Provider, ProviderError, Turn, make_provider

FREE_PLANS = ("free", "local")
EEA = frozenset(
	"AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO".split()
)
REGIONS = {"EEA": EEA, "CH": frozenset({"CH"}), "GB": frozenset({"GB"})}
MODEL_TTL = 3600.0
MODEL_RETRY_SECONDS = 300.0  # a failed model lookup is tried again sooner
PLACEHOLDER = re.compile(r"\{([A-Z][A-Z0-9_]*)\}")


def load_free(path: Path) -> dict:
	data = json.loads(Path(path).read_text(encoding="utf-8"))
	ids = [c["id"] for c in data["columns"]]
	if len(ids) != len(set(ids)):
		raise ValueError("column ids must be unique")
	sources = [s["id"] for c in data["columns"] for s in c.get("free") or []]
	if len(sources) != len(set(sources)):
		raise ValueError("free source ids must be unique")
	return data


def blocked_for(source: dict, country: str | None) -> bool:
	"""A source with `not_for_regions` is kept from visitors in those regions, and from visitors
	whose country is unknown, since the terms can't be shown to hold for them."""
	regions = source.get("not_for_regions") or []
	if not regions:
		return False
	if not country or len(country) != 2 or country.upper() in ("XX", "T1"):
		return True
	country = country.upper()
	return any(country in REGIONS.get(r, frozenset({r})) for r in regions)


def expand(source: dict, env: Mapping[str, str]) -> tuple[dict | None, str]:
	"""The source with `{VARIABLE}` placeholders filled from the environment, or None and why."""
	if source.get("key_env") and not env.get(source["key_env"]):
		return None, f"no {source['key_env']} on the server"
	for name in [source.get("project_id_env"), *(source.get("required_env") or [])]:
		if name and not env.get(name):
			return None, f"no {name} on the server"
	filled = dict(source)
	for field in ("base_url",):
		value = filled.get(field)
		if not value:
			continue
		missing = [m for m in PLACEHOLDER.findall(value) if not env.get(m)]
		if missing:
			return None, f"no {missing[0]} on the server"
		filled[field] = PLACEHOLDER.sub(lambda m: env[m.group(1)], value)
	return filled, ""


def utc_day(now: float) -> str:
	return datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d")


class Budget:
	"""Daily request and token allowances per source and per budget group, plus a per-minute
	request cap. Counts are kept in a JSON file, so a restart does not hand out a fresh day."""

	def __init__(self, limits: dict, path: Path | None = None, clock: Callable[[], float] = time.time):
		self.limits = limits
		self.path = Path(path) if path else None
		self.clock = clock
		self.lock = threading.Lock()
		self.state: dict = {"day": utc_day(clock()), "requests": {}, "tokens": {}}
		self.minute: dict[str, list[float]] = {}
		if self.path and self.path.exists():
			try:
				saved = json.loads(self.path.read_text(encoding="utf-8"))
				if saved.get("day") == self.state["day"]:
					self.state = saved
			except (OSError, json.JSONDecodeError):
				pass

	def _roll(self) -> None:
		today = utc_day(self.clock())
		if self.state["day"] != today:
			self.state = {"day": today, "requests": {}, "tokens": {}}

	def _save(self) -> None:
		if not self.path:
			return
		self.path.parent.mkdir(parents=True, exist_ok=True)
		tmp = self.path.with_suffix(".tmp")
		tmp.write_text(json.dumps(self.state), encoding="utf-8")
		tmp.replace(self.path)

	@staticmethod
	def keys(source: dict) -> list[str]:
		return [source["id"]] + ([source["budget_group"]] if source.get("budget_group") else [])

	def _limit(self, key: str, source: dict, field: str):
		if key == source["id"]:
			return source.get(field)
		return (self.limits.get(key) or {}).get(field)

	def room(self, source: dict) -> tuple[bool, str]:
		with self.lock:
			self._roll()
			return self._room(source)

	def _room(self, source: dict) -> tuple[bool, str]:
		now = self.clock()
		for key in self.keys(source):
			daily = self._limit(key, source, "daily_requests")
			if daily is not None and self.state["requests"].get(key, 0) >= daily:
				return False, "today's free allowance is used up"
			tokens = self._limit(key, source, "daily_tokens")
			if tokens is not None and self.state["tokens"].get(key, 0) >= tokens:
				return False, "today's free token allowance is used up"
			rpm = self._limit(key, source, "rpm")
			recent = [t for t in self.minute.get(key, []) if now - t < 60]
			self.minute[key] = recent
			if rpm is not None and len(recent) >= rpm:
				return False, "busy this minute"
		return True, ""

	def spend_request(self, source: dict) -> tuple[bool, str]:
		with self.lock:
			self._roll()
			ok, why = self._room(source)
			if not ok:
				return False, why
			now = self.clock()
			for key in self.keys(source):
				self.state["requests"][key] = self.state["requests"].get(key, 0) + 1
				self.minute.setdefault(key, []).append(now)
			self._save()
			return True, ""

	def spend_tokens(self, source: dict, count: int) -> None:
		if not count:
			return
		with self.lock:
			self._roll()
			for key in self.keys(source):
				self.state["tokens"][key] = self.state["tokens"].get(key, 0) + int(count)
			self._save()

	def used(self, source: dict) -> dict:
		with self.lock:
			self._roll()
			return {
				"requests": self.state["requests"].get(source["id"], 0),
				"daily_requests": source.get("daily_requests"),
			}


class VisitorLimits:
	"""Per visitor: one request at a time, and a cap per hour and per day."""

	def __init__(self, per_hour: int, per_day: int, clock: Callable[[], float] = time.time):
		self.per_hour = per_hour
		self.per_day = per_day
		self.clock = clock
		self.lock = threading.Lock()
		self.history: dict[str, list[float]] = {}
		self.active: set[str] = set()

	def admit(self, visitor: str) -> tuple[bool, str]:
		with self.lock:
			now = self.clock()
			times = [t for t in self.history.get(visitor, []) if now - t < 86400]
			self.history[visitor] = times
			if visitor in self.active:
				return False, "Your last comparison is still running. It will finish in a minute or two."
			if len(times) >= self.per_day:
				return False, f"You have run {self.per_day} comparisons today. Come back tomorrow."
			if sum(1 for t in times if now - t < 3600) >= self.per_hour:
				return False, f"You have run {self.per_hour} comparisons this hour. Try again later."
			times.append(now)
			self.active.add(visitor)
			if len(self.history) > 50000:
				self.history = {k: v for k, v in self.history.items() if v and now - v[-1] < 86400}
			return True, ""

	def done(self, visitor: str) -> None:
		with self.lock:
			self.active.discard(visitor)


def cooldown_for(error: Exception) -> tuple[float, str]:
	"""How long to rest a source after the host refused it, and a plain reason."""
	status = getattr(error, "status", None)
	if status == 429:
		wait = getattr(error, "retry_after", None)
		return max(wait or 0, 900.0), "the free quota is busy or used up"
	if status == 402:
		return 86400.0, "the host asked for payment, so this source is off for today"
	if status in (401, 403):
		return 21600.0, "the host refused the key"
	if status == 404:
		return 21600.0, "the host no longer offers this model"
	if status is not None and 400 <= status < 500:
		return 3600.0, f"the host rejected the request (HTTP {status})"
	return 600.0, "the host did not answer"


def free_client(source: dict) -> Client:
	"""No client retries: each attempt has to draw on the free allowance, and the next source takes
	over when a host refuses."""
	return Client(timeout=float(source.get("timeout_seconds", 90)), retries=0)


class FreeCatalog:
	"""Chooses the free source for a column, resolves its model from the host's model list and keeps
	the allowances."""

	def __init__(
		self,
		config: dict,
		env: Mapping[str, str],
		budget: Budget,
		allow_trial: bool = False,
		clock: Callable[[], float] = time.time,
		client_factory: Callable[[dict], Client] | None = None,
	):
		self.config = config
		self.env = env
		self.budget = budget
		self.allow_trial = allow_trial
		self.clock = clock
		self.client_factory = client_factory or free_client
		self.columns = {c["id"]: c for c in config["columns"]}
		self.lock = threading.Lock()
		self.models: dict[str, tuple[float, str | None, str]] = {}
		self.cooling: dict[str, tuple[float, str]] = {}

	def plan_ok(self, source: dict) -> tuple[bool, str]:
		plan = source.get("plan")
		if plan in FREE_PLANS:
			return True, ""
		if plan == "trial" and self.allow_trial:
			return True, ""
		if plan == "trial":
			return False, "trial terms cover testing only, so visitor runs leave it off"
		return False, f"plan {plan!r} is not free"

	def provider(self, source: dict) -> Provider:
		return make_provider(source, self.env, self.client_factory(source))

	def _model(self, source: dict) -> tuple[str | None, str]:
		now = self.clock()
		with self.lock:
			cached = self.models.get(source["id"])
			if cached and now - cached[0] < (MODEL_TTL if cached[1] else MODEL_RETRY_SECONDS):
				return cached[1], cached[2]
		provider = self.provider(source)
		try:
			model, why = provider.resolve_model(), ""
		except (ProviderError, HttpError) as e:
			model, why = None, str(e)[:200]
		if model and source.get("guard") == "zero-price" and not model.endswith(":free"):
			model, why = None, f"{model} is not a :free model"
		with self.lock:
			self.models[source["id"]] = (now, model, why)
		return model, why

	def cool(self, source: dict, error: Exception) -> str:
		if isinstance(error, AllowanceUsed):
			return str(error)
		seconds, why = cooldown_for(error)
		with self.lock:
			self.cooling[source["id"]] = (self.clock() + seconds, why)
			if getattr(error, "status", None) == 404:
				self.models.pop(source["id"], None)
		return why

	def status(self, source: dict, country: str | None, resolve: bool = True) -> dict:
		"""Whether the source can serve this visitor now, with the model it would use."""
		base = {"id": source["id"], "host": source.get("host", source["id"]), "model": None}
		ok, why = self.plan_ok(source)
		if not ok:
			return {**base, "ready": False, "reason": why}
		if blocked_for(source, country):
			return {**base, "ready": False, "reason": "its free terms don't cover visitors from your region"}
		filled, why = expand(source, self.env)
		if filled is None:
			return {**base, "ready": False, "reason": why}
		with self.lock:
			until = self.cooling.get(source["id"])
		if until and until[0] > self.clock():
			return {**base, "ready": False, "reason": until[1]}
		ok, why = self.budget.room(source)
		if not ok:
			return {**base, "ready": False, "reason": why}
		if not resolve:
			return {**base, "ready": True, "reason": ""}
		model, why = self._model(filled)
		if not model:
			return {**base, "ready": False, "reason": why or "no free model is listed today"}
		return {**base, "ready": True, "reason": "", "model": model, "source": {**filled, "model": model}}

	def warm(self) -> None:
		"""Resolve every usable source's model now, so the first visitor does not wait for it."""
		for column in self.columns.values():
			for source in column.get("free") or []:
				filled, _ = expand(source, self.env)
				if filled is not None and self.plan_ok(source)[0]:
					self._model(filled)

	def candidates(self, column_id: str, country: str | None) -> tuple[list[dict], list[dict]]:
		"""(ready sources in preference order, every source's status) for one column."""
		ready, seen = [], []
		for source in self.columns[column_id].get("free") or []:
			state = self.status(source, country)
			seen.append({k: v for k, v in state.items() if k != "source"})
			if state["ready"]:
				ready.append(state["source"])
		return ready, seen


class AllowanceUsed(ProviderError):
	"""The source's free allowance has no room; nothing was sent."""


class BudgetedProvider:
	"""A provider whose every request draws on the source's free allowance first."""

	def __init__(self, provider: Provider, source: dict, budget: Budget):
		self._provider = provider
		self._source = source
		self._budget = budget
		self.requests = 0
		self.last_error: Exception | None = None
		if source.get("model"):
			provider.model = source["model"]

	@property
	def model(self) -> str:
		return self._provider.model

	def __getattr__(self, name):
		return getattr(self._provider, name)

	def begin(self, system, prompt, tools, scenario=None):
		self._provider.begin(system, prompt, tools, scenario)

	def step(self) -> Turn:
		ok, why = self._budget.spend_request(self._source)
		if not ok:
			self.last_error = AllowanceUsed(why)
			raise self.last_error
		self.requests += 1
		try:
			turn = self._provider.step()
		except (HttpError, ProviderError) as e:
			self.last_error = e
			raise
		self._budget.spend_tokens(self._source, (turn.input_tokens or 0) + (turn.output_tokens or 0))
		return turn

	def answer(self, turn, results):
		self._provider.answer(turn, results)
