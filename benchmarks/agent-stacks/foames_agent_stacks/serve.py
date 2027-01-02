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

"""The visitor-run comparison: a small web service beside the public demo.

A visitor picks one of the fixed questions and the vendor columns, and each column answers through
the same FoaMES MCP tools on the demo site:

- Free: a live run on the free source that serves the column right now (free.py picks it and keeps
  the allowances);
- Simulated: the newest recorded run of the vendor's own model, re-checked against today's data;
- Auto (the default): Free where a free source has room, Simulated otherwise.

The provider keys live only in this service's environment. Visitors send a question id and column
ids, never text, so nothing a visitor types reaches a model. Writes are always held. Each answer
says which mode, model and host produced it.
"""

from __future__ import annotations

import json
import queue
import re
import secrets
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources

from foames_agent_stacks.free import Budget, BudgetedProvider, FreeCatalog, VisitorLimits, blocked_for
from foames_agent_stacks.http import HttpError
from foames_agent_stacks.recorded import rescore
from foames_agent_stacks.runner import run_scenario
from foames_agent_stacks.scenarios import ground_truth
from foames_agent_stacks.site import Site, SiteError
from foames_agent_stacks.toolbox import Toolbox

MODES = ("auto", "free", "simulated")
TRUTH_TTL = 300.0
RUN_TTL = 3600.0
MAX_BODY = 4096
MAX_SOURCE_TRIES = 3
RUN_ID = re.compile(r"^[A-Za-z0-9_-]{8,40}$")
STATIC = {
	"/": ("index.html", "text/html; charset=utf-8"),
	"/static/app.js": ("app.js", "text/javascript; charset=utf-8"),
	"/static/app.css": ("app.css", "text/css; charset=utf-8"),
}
CONTENT_SECURITY_POLICY = "; ".join(
	(
		"default-src 'none'",
		"script-src 'self'",
		"style-src 'self'",
		"connect-src 'self'",
		"img-src 'self'",
		"base-uri 'none'",
		"form-action 'none'",
		"frame-ancestors 'none'",
	)
)
SECURITY_HEADERS = {
	"Content-Security-Policy": CONTENT_SECURITY_POLICY,
	"X-Content-Type-Options": "nosniff",
	"Referrer-Policy": "no-referrer",
	"Permissions-Policy": "camera=(), microphone=(), geolocation=()",
	"Cross-Origin-Opener-Policy": "same-origin",
}


@dataclass
class Item:
	column: str
	state: str = "queued"
	record: dict | None = None
	message: str = ""
	tried: list[dict] = field(default_factory=list)


@dataclass
class Run:
	id: str
	visitor: str
	country: str | None
	scenario: str
	mode: str
	created: float
	items: list[Item]

	def finished(self) -> bool:
		return all(i.state in ("done", "unavailable", "error") for i in self.items)


def public_record(record: dict) -> dict:
	"""What the page shows of a record: everything except fields only the batch report needs."""
	keep = {
		k: record.get(k)
		for k in (
			"mode",
			"column",
			"vendor",
			"model",
			"host",
			"plan",
			"open_weights",
			"notes",
			"answer",
			"stop",
			"error",
			"checks",
			"score",
			"passed",
			"tool_calls",
			"writes_held",
			"input_tokens",
			"output_tokens",
			"seconds",
			"started_at",
			"recorded_stack",
			"cached_seconds",
		)
		if k in record
	}
	keep["calls"] = [
		{k: c.get(k) for k in ("name", "arguments", "result", "is_error", "write", "sent")}
		for turn in record.get("turns") or []
		for c in turn.get("calls") or []
	]
	return keep


class Service:
	def __init__(
		self,
		free_config: dict,
		scenarios: list[dict],
		site_factory: Callable[[], Site],
		env: Mapping[str, str],
		budget: Budget,
		recorded: dict[tuple[str, str], dict] | None = None,
		allow_trial: bool = False,
		clock: Callable[[], float] = time.time,
		catalog: FreeCatalog | None = None,
	):
		self.config = free_config
		self.limits = dict(free_config.get("limits") or {})
		self.columns = {c["id"]: c for c in free_config["columns"]}
		self.scenarios = {s["id"]: s for s in scenarios}
		self.site_factory = site_factory
		self.budget = budget
		self.recorded = recorded or {}
		self.clock = clock
		self.catalog = catalog or FreeCatalog(free_config, env, budget, allow_trial=allow_trial, clock=clock)
		self.visitors = VisitorLimits(
			int(self.limits.get("visitor_runs_per_hour", 6)),
			int(self.limits.get("visitor_runs_per_day", 20)),
			clock=clock,
		)
		self.queue: queue.Queue = queue.Queue(maxsize=int(self.limits.get("queue", 24)))
		self.runs: dict[str, Run] = {}
		self.lock = threading.Lock()
		self.truths: dict[str, tuple[float, dict]] = {}
		self.cache: dict[tuple, tuple[float, dict]] = {}
		self.admitting = threading.Lock()
		self.last_live: dict[tuple[str, str], dict] = {}
		self.workers: list[threading.Thread] = []

	# Lifecycle --------------------------------------------------------------------------------

	def start(self) -> None:
		threading.Thread(target=self._warm, name="stacks-warm", daemon=True).start()
		for n in range(int(self.limits.get("workers", 2))):
			worker = threading.Thread(target=self._work, name=f"stacks-worker-{n}", daemon=True)
			worker.start()
			self.workers.append(worker)

	def _warm(self) -> None:
		while True:
			try:
				self.catalog.warm()
			except Exception:  # a failed listing is retried on the next round
				pass
			time.sleep(1800)

	# What the page asks -----------------------------------------------------------------------

	def catalog_view(self, country: str | None) -> dict:
		columns = []
		for column in self.config["columns"]:
			ready, seen = self.catalog.candidates(column["id"], country)
			recorded = sorted(
				{sc for (stack, sc) in self.recorded if stack in (column.get("simulated") or [])}
			)
			columns.append(
				{
					"id": column["id"],
					"vendor": column.get("vendor", ""),
					"label": column.get("label", column["id"]),
					"family": column.get("family", ""),
					"free": {
						"ready": bool(ready),
						"host": ready[0].get("host") if ready else None,
						"model": ready[0].get("model") if ready else None,
						"open_weights": bool(ready and ready[0].get("open_weights")),
						"notes": ready[0].get("notes", "") if ready else "",
						"reason": "" if ready else self._why_not(column, seen),
					},
					"simulated": {"scenarios": recorded},
				}
			)
		return {
			"notice": self.config.get("notice", ""),
			"limits": {
				k: self.limits.get(k)
				for k in ("visitor_runs_per_hour", "visitor_runs_per_day", "columns_per_run")
			},
			"scenarios": [
				{k: s.get(k) for k in ("id", "title", "prompt", "stage")} for s in self.scenarios.values()
			],
			"columns": columns,
		}

	@staticmethod
	def _why_not(column: dict, seen: list[dict]) -> str:
		"""A visitor-facing reason: server details (which variable is missing) stay in `free`."""
		if not seen:
			return column.get("why_no_free") or "no free source is configured for this column"
		reasons = []
		for state in seen:
			reason = state.get("reason") or ""
			if reason.startswith("no ") and reason.endswith(" on the server"):
				continue
			line = f"{state['host']}: {reason}"
			if reason and line not in reasons:
				reasons.append(line)
		return "; ".join(reasons) or "no free source is set up on this server yet"

	def submit(self, visitor: str, country: str | None, body) -> tuple[int, dict]:
		if not isinstance(body, dict):
			return 400, {"error": "send a JSON object"}
		scenario = body.get("scenario")
		columns = body.get("columns")
		mode = body.get("mode", "auto")
		if scenario not in self.scenarios:
			return 400, {"error": "unknown question"}
		if mode not in MODES:
			return 400, {"error": "unknown mode"}
		if (
			not isinstance(columns, list)
			or not columns
			or not all(isinstance(c, str) and c in self.columns for c in columns)
		):
			return 400, {"error": "choose at least one known column"}
		columns = list(dict.fromkeys(columns))
		if len(columns) > int(self.limits.get("columns_per_run", 8)):
			return 400, {"error": f"choose at most {self.limits.get('columns_per_run', 8)} columns"}
		with self.admitting:  # one visitor at a time checks room, is admitted and queues
			return self._admit(visitor, country, str(scenario), str(mode), columns)

	def _admit(
		self, visitor: str, country: str | None, scenario: str, mode: str, columns: list
	) -> tuple[int, dict]:
		if self.queue.qsize() + len(columns) > self.queue.maxsize:
			return 503, {"error": "The comparison is busy with other visitors. Try again in a minute."}
		ok, why = self.visitors.admit(visitor)
		if not ok:
			return 429, {"error": why}
		run = Run(
			id=secrets.token_urlsafe(12),
			visitor=visitor,
			country=country,
			scenario=scenario,
			mode=mode,
			created=self.clock(),
			items=[Item(c) for c in columns],
		)
		with self.lock:
			self._purge()
			self.runs[run.id] = run
		for item in run.items:
			try:
				self.queue.put_nowait((run, item))
			except queue.Full:
				item.state, item.message = "error", "the queue filled up; run this column again"
		self._settle(run)
		return 202, {"id": run.id}

	def view(self, run_id: str) -> dict | None:
		with self.lock:
			run = self.runs.get(run_id)
		if run is None:
			return None
		return {
			"id": run.id,
			"scenario": run.scenario,
			"mode": run.mode,
			"finished": run.finished(),
			"items": [
				{
					"column": i.column,
					"state": i.state,
					"message": i.message,
					"tried": i.tried,
					"record": public_record(i.record) if i.record else None,
				}
				for i in run.items
			],
		}

	# Work -------------------------------------------------------------------------------------

	def _purge(self) -> None:
		now = self.clock()
		for run_id in [r.id for r in self.runs.values() if now - r.created > RUN_TTL]:
			del self.runs[run_id]

	def _settle(self, run: Run) -> None:
		if run.finished():
			self.visitors.done(run.visitor)

	def _work(self) -> None:
		while True:
			run, item = self.queue.get()
			try:
				item.state = "running"
				self.process(run, item)
			except Exception as e:  # a worker must survive anything one run does
				item.state, item.message = "error", f"the run failed: {type(e).__name__}"
			finally:
				self._settle(run)
				self.queue.task_done()

	def _truth(self, site: Site, scenario: dict) -> dict:
		now = self.clock()
		with self.lock:
			cached = self.truths.get(scenario["id"])
		if cached and now - cached[0] < TRUTH_TTL:
			return cached[1]
		truth, problems = ground_truth(site, scenario)
		if not problems:  # partial truth is used once and asked again next time
			with self.lock:
				self.truths[scenario["id"]] = (now, truth)
		return truth

	def _visitor_scenario(self, scenario: dict) -> dict:
		limited = dict(scenario)
		for key, limit in (
			("max_turns", "max_turns"),
			("max_tool_calls", "max_tool_calls"),
			("time_limit_seconds", "time_limit_seconds"),
		):
			if self.limits.get(limit) is not None:
				limited[key] = min(int(scenario.get(key, 10**6)), int(self.limits[limit]))
		return limited

	def process(self, run: Run, item: Item) -> None:
		column = self.columns[item.column]
		scenario = self._visitor_scenario(self.scenarios[run.scenario])
		cache_for = float(self.limits.get("cache_minutes", 10)) * 60
		now = self.clock()
		for mode in ("free", "simulated") if run.mode == "auto" else (run.mode,):
			key = self._cache_key(item.column, run.scenario, mode, run.country)
			with self.lock:
				hit = self.cache.get(key)
			if hit and now - hit[0] < cache_for:
				item.record = {**hit[1], "cached_seconds": round(now - hit[0])}
				item.state = "done"
				return
			try:
				site = self.site_factory()
				info = site.initialize()
				tools = site.list_tools()
				truth = self._truth(site, scenario)
			except (SiteError, HttpError) as e:
				item.state, item.message = "error", f"the demo site did not answer ({str(e)[:120]})"
				return
			if mode == "free":
				record = self._free(item, column, scenario, site, info, tools, truth, run.country)
			else:
				record = self._simulated(item, column, scenario, truth, replay_free=run.mode == "auto")
			if record is not None:
				# a replay of a free run is cheap and belongs to Auto only, so it stays out of the cache
				if record.get("stop") == "answer" and record.get("mode") != "free-replay":
					with self.lock:
						self.cache[key] = (self.clock(), record)
				item.record, item.state = record, "done"
				return
		item.state = "unavailable"
		if not item.message:
			item.message = "no free source has room and no recording exists for this question yet"

	def _cache_key(self, column_id: str, scenario_id: str, mode: str, country: str | None) -> tuple:
		"""Free answers are shared only between visitors who may use the same sources."""
		if mode != "free":
			return (column_id, scenario_id, mode)
		sources = self.columns[column_id].get("free") or []
		allowed = tuple(s["id"] for s in sources if not blocked_for(s, country))
		return (column_id, scenario_id, mode, allowed)

	def _free(self, item, column, scenario, site, info, tools, truth, country) -> dict | None:
		ready, seen = self.catalog.candidates(column["id"], country)
		if not ready:
			item.message = f"Free: {self._why_not(column, seen)}."
			return None
		for source in ready[:MAX_SOURCE_TRIES]:
			provider = BudgetedProvider(self.catalog.provider(source), source, self.budget)
			toolbox = Toolbox(
				site, tools, allowed_writes=tuple(scenario.get("writes") or ()), writes="dry-run"
			)
			record = run_scenario(
				{**source, "vendor": column.get("vendor", ""), "label": column.get("label", "")},
				provider,
				toolbox,
				scenario,
				truth,
				info.get("instructions") or "",
				"live",
			)
			error = provider.last_error
			if record["stop"] == "error" and provider.requests <= 1 and not toolbox.calls:
				reason = self.catalog.cool(source, error) if error else "the host refused the request"
				item.tried.append(
					{"host": source.get("host"), "model": source.get("model"), "reason": reason}
				)
				continue
			record.update(
				mode="reference" if source.get("api") == "mock" else "free",
				column=column["id"],
				host=source.get("host"),
				plan=source.get("plan"),
				open_weights=bool(source.get("open_weights")),
				notes=source.get("notes", ""),
			)
			if record["stop"] == "answer" and record["mode"] == "free":
				with self.lock:
					self.last_live[(column["id"], scenario["id"])] = record
			return record
		item.message = "Free: every free source refused this run: " + "; ".join(
			f"{t['host']}: {t['reason']}" for t in item.tried
		)
		return None

	def _simulated(self, item, column, scenario, truth, replay_free: bool = False) -> dict | None:
		found = [
			(stack_id, self.recorded[(stack_id, scenario["id"])])
			for stack_id in column.get("simulated") or []
			if self.recorded.get((stack_id, scenario["id"]))
		]
		if found:  # the newest recording across the column's stacks
			stack_id, recorded = max(found, key=lambda pair: pair[1].get("started_at") or "")
			record = rescore(recorded, scenario, truth)
			record.update(
				mode="simulated",
				column=column["id"],
				host=f"{column.get('vendor', '')} API (recorded run)",
				recorded_stack=stack_id,
				notes=f"Replays the answer {recorded.get('model')} gave on {recorded.get('started_at', '')[:10]}, "
				"checked again against this site's data.",
			)
			return record
		with self.lock:
			live = self.last_live.get((column["id"], scenario["id"])) if replay_free else None
		if live:  # Auto only: the last live free answer, labelled as a replay of that free run
			return {
				**rescore(live, scenario, truth),
				"mode": "free-replay",
				"notes": f"Replays the free run from {live.get('started_at', '')}, checked again against this site's data.",
			}
		why = "no recorded run of this vendor's model exists for this question yet"
		item.message = f"{item.message} Simulated: {why}." if item.message else why
		return None


# HTTP ---------------------------------------------------------------------------------------------


def asset(name: str) -> bytes:
	return resources.files("foames_agent_stacks").joinpath("web", name).read_bytes()


def make_handler(service: Service, trusted_proxies: frozenset[str]):
	class Handler(BaseHTTPRequestHandler):
		server_version = "foames-agent-stacks"
		sys_version = ""

		def log_message(self, fmt, *args):
			"""Keep visitor addresses out of the logs: the access log stays off."""

		def _peer_trusted(self) -> bool:
			return self.client_address[0] in trusted_proxies

		def visitor(self) -> str:
			if self._peer_trusted():
				forwarded = self.headers.get("CF-Connecting-IP") or self.headers.get("X-Real-IP")
				if forwarded:
					return forwarded.strip()[:64]
			return self.client_address[0]

		def country(self) -> str | None:
			if self._peer_trusted():
				value = (self.headers.get("CF-IPCountry") or "").strip().upper()
				return value[:2] or None
			return None

		def send(self, status: int, body: bytes, content_type: str, cache: str = "no-store") -> None:
			self.send_response(status)
			self.send_header("Content-Type", content_type)
			self.send_header("Content-Length", str(len(body)))
			self.send_header("Cache-Control", cache)
			for key, value in SECURITY_HEADERS.items():
				self.send_header(key, value)
			self.end_headers()
			if self.command != "HEAD":
				self.wfile.write(body)

		def send_json(self, status: int, payload) -> None:
			self.send(status, json.dumps(payload).encode(), "application/json")

		def do_GET(self):
			path = self.path.split("?", 1)[0]
			if path in STATIC:
				name, content_type = STATIC[path]
				self.send(200, asset(name), content_type, cache="public, max-age=300")
			elif path == "/healthz":
				self.send(200, b"ok", "text/plain")
			elif path == "/api/catalog":
				self.send_json(200, service.catalog_view(self.country()))
			elif path.startswith("/api/runs/") and RUN_ID.match(path[len("/api/runs/") :]):
				view = service.view(path[len("/api/runs/") :])
				if view:
					self.send_json(200, view)
				else:
					self.send_json(404, {"error": "unknown run"})
			else:
				self.send_json(404, {"error": "not found"})

		def do_HEAD(self):
			self.do_GET()

		def do_POST(self):
			if self.path.split("?", 1)[0] != "/api/runs":
				return self.send_json(404, {"error": "not found"})
			origin = self.headers.get("Origin")
			host = self.headers.get("Host", "")
			if origin and origin.split("://", 1)[-1] != host:
				return self.send_json(403, {"error": "cross-site request"})
			content_type = self.headers.get("Content-Type", "")
			if content_type.split(";")[0].strip() != "application/json":
				return self.send_json(415, {"error": "send application/json"})
			try:
				length = int(self.headers.get("Content-Length") or 0)
			except ValueError:
				length = -1
			if length <= 0 or length > MAX_BODY:
				return self.send_json(413, {"error": "request too large"})
			try:
				body = json.loads(self.rfile.read(length))
			except (json.JSONDecodeError, UnicodeDecodeError):
				return self.send_json(400, {"error": "send a JSON object"})
			status, payload = service.submit(self.visitor(), self.country(), body)
			self.send_json(status, payload)

	return Handler


def serve(service: Service, host: str, port: int, trusted_proxies: frozenset[str]) -> ThreadingHTTPServer:
	service.start()
	httpd = ThreadingHTTPServer((host, port), make_handler(service, trusted_proxies))
	httpd.daemon_threads = True
	return httpd
