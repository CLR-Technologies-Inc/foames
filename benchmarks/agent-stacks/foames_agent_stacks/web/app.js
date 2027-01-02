// Copyright 2026 CLR Technologies Inc.
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.
//
// SPDX-License-Identifier: Apache-2.0

// The side-by-side page. Everything from the service is set with textContent, never as HTML.
(function () {
	"use strict";
	const api = (path, options) =>
		fetch(path, options).then((r) => r.json().then((body) => ({ status: r.status, body })));
	const $ = (id) => document.getElementById(id);
	const checkedValues = (box) =>
		Array.from(box.querySelectorAll("input:checked"), (i) => i.value);
	let catalog = null;
	let polling = null;

	function failed(message) {
		return () => {
			$("status").textContent = message;
			$("run").disabled = false;
		};
	}

	function el(tag, className, text) {
		const node = document.createElement(tag);
		if (className) node.className = className;
		if (text !== undefined && text !== null) node.textContent = String(text);
		return node;
	}

	function option(type, name, value, title, detail, checked) {
		const label = el("label", "option");
		const input = el("input");
		input.type = type;
		input.name = name;
		input.value = value;
		input.checked = !!checked;
		label.append(input, " ", el("span", "title", title));
		if (detail) label.append(el("span", "detail", detail));
		return label;
	}

	function freeChip(column) {
		const free = column.free;
		if (free.ready) {
			const text = "Free now: " + free.model + " on " + free.host;
			return el("span", "chip free", text);
		}
		return el("span", "chip off", "Free: not available now");
	}

	function simChip(column, scenario) {
		const has = column.simulated.scenarios.includes(scenario);
		return el(
			"span",
			has ? "chip sim" : "chip off",
			has ? "Simulated: recorded run" : "Simulated: no recording yet"
		);
	}

	function drawColumns() {
		const scenario = selected("scenario");
		const box = $("columns");
		const ticked = new Set(checkedValues(box));
		const first = !ticked.size;
		let room = catalog.limits.columns_per_run || catalog.columns.length;
		box.replaceChildren();
		for (const column of catalog.columns) {
			let on = ticked.has(column.id);
			if (first && room > 0) {
				on = Boolean(column.free.ready || column.simulated.scenarios.length);
				if (on) room -= 1;
			}
			const label = option("checkbox", "column", column.id, column.label, column.family, on);
			label.append(freeChip(column), simChip(column, scenario));
			if (!column.free.ready && column.free.reason) {
				label.append(el("span", "detail", column.free.reason));
			}
			box.append(label);
		}
	}

	function selected(name) {
		const input = document.querySelector('input[name="' + name + '"]:checked');
		return input ? input.value : null;
	}

	function load(first) {
		const loaded = api("api/catalog").then(({ body }) => {
			catalog = body;
			if (first) {
				const questions = $("questions");
				body.scenarios.forEach((s, i) => {
					questions.append(
						option("radio", "scenario", s.id, s.title, s.prompt, i === 0)
					);
				});
				questions.addEventListener("change", drawColumns);
			}
			drawColumns();
			$("notice").textContent = body.notice;
			const l = body.limits;
			$("limits").textContent =
				"Each visitor can run " +
				l.visitor_runs_per_hour +
				" comparisons an hour and " +
				l.visitor_runs_per_day +
				" a day.";
		});
		loaded.catch(failed("The page could not load the list of vendors. Reload to try again."));
	}

	function verdictOf(record) {
		if (record.passed) return "Correct";
		if (record.stop === "answer") return "Not correct";
		return "Stopped: " + record.stop;
	}

	function markOf(check) {
		if (check.passed === null) return "–";
		return check.passed ? "✓" : "✗";
	}

	function card(item) {
		const column = catalog.columns.find((c) => c.id === item.column) || { label: item.column };
		const box = el("article", "card");
		box.append(el("h3", null, column.label));
		const record = item.record;
		if (!record) {
			const text =
				item.state === "queued" || item.state === "running" ? "Working…" : item.message;
			box.append(el("p", "note", text));
			for (const t of item.tried || []) {
				box.append(el("p", "note", "Tried " + t.host + " (" + t.model + "): " + t.reason));
			}
			return box;
		}
		const modes = {
			free: "Live, free",
			simulated: "Simulated",
			"free-replay": "Replay of a free run",
			reference: "Scripted, no model",
		};
		let who = (modes[record.mode] || record.mode) + " · " + record.model + " · " + record.host;
		if (record.open_weights) who += " · open weights";
		if (record.cached_seconds !== undefined) {
			who += " · answered " + Math.round(record.cached_seconds / 60) + " min ago";
		}
		box.append(el("div", "who", who));
		box.append(el("p", "verdict " + (record.passed ? "pass" : "fail"), verdictOf(record)));
		if (record.error) box.append(el("p", "note", record.error));
		box.append(el("div", "answer", record.answer || "(no answer)"));
		const checks = el("ul", "checks");
		for (const c of record.checks || []) {
			const mark = markOf(c);
			checks.append(
				el("li", null, mark + " " + c.label + (c.detail ? " (" + c.detail + ")" : ""))
			);
		}
		box.append(checks);
		const calls = el("details");
		calls.append(
			el("summary", null, record.tool_calls + " tool calls, " + record.seconds + " s")
		);
		for (const c of record.calls || []) {
			const held = c.write && !c.sent ? " (held, not sent)" : "";
			calls.append(el("p", "note", c.name + held));
			calls.append(el("pre", null, JSON.stringify(c.arguments, null, 1)));
		}
		box.append(calls);
		if (record.notes) box.append(el("p", "note", record.notes));
		return box;
	}

	function draw(view) {
		const results = $("results");
		results.replaceChildren(...view.items.map(card));
		$("r-title").hidden = false;
	}

	function poll(id, misses = 0) {
		const polled = api("api/runs/" + encodeURIComponent(id)).then(({ status, body }) => {
			if (status !== 200) {
				$("status").textContent = body.error || "The run was lost.";
				$("run").disabled = false;
				return;
			}
			draw(body);
			if (body.finished) {
				$("status").textContent = "Done.";
				$("run").disabled = false;
				load(false);
			} else {
				polling = setTimeout(() => poll(id), 2000);
			}
		});
		polled.catch(() => {
			// the server keeps working: ride out a few dropped polls before giving up
			if (misses < 5) {
				$("status").textContent = "Reconnecting…";
				polling = setTimeout(() => poll(id, misses + 1), 2000 * (misses + 1));
			} else {
				failed("The page lost touch with the run. Press Run to ask again.")();
			}
		});
	}

	function run() {
		const columns = checkedValues($("columns"));
		if (!columns.length) {
			$("status").textContent = "Choose at least one vendor.";
			return;
		}
		clearTimeout(polling);
		$("run").disabled = true;
		$("status").textContent = "Running…";
		const sent = api("api/runs", {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify({
				scenario: selected("scenario"),
				columns,
				mode: selected("mode"),
			}),
		}).then(({ status, body }) => {
			if (status !== 202) {
				$("status").textContent = body.error || "The run was refused.";
				$("run").disabled = false;
				return;
			}
			poll(body.id);
		});
		sent.catch(failed("The run could not be started. Try again in a moment."));
	}

	document.addEventListener("DOMContentLoaded", () => {
		$("run").addEventListener("click", run);
		load(true);
	});
})();
