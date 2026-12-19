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

"""Read machine tools through an MTConnect agent and post their state, counts and alarms to FoaMES.

	python -m foames_mtconnect probe   --config mtconnect.json
	python -m foames_mtconnect current --config mtconnect.json
	python -m foames_mtconnect run     --config mtconnect.json --dry-run --once
	python -m foames_mtconnect run     --config mtconnect.json --checkpoint state.json --site https://foames.example.com

`probe` lists the agent's devices and what the bridge does with each data item. `current` prints the
events the agent's current values would make, as JSON Lines, and posts nothing. `run` follows the
agent's buffer and posts to FoaMES. The webhook secret is read from FOAMES_WEBHOOK_SECRET. The bridge
only sends GET requests to the agent and never writes to a machine.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time

from foames_mtconnect import config
from foames_mtconnect.agent import AgentError
from foames_mtconnect.mapping import STATE_TYPES, MappingError
from foames_mtconnect.sender import SendError, WebhookSender


def build_parser() -> argparse.ArgumentParser:
	parser = argparse.ArgumentParser(prog="python -m foames_mtconnect", description=__doc__.splitlines()[0])
	sub = parser.add_subparsers(dest="command", required=True)
	probe = sub.add_parser("probe", help="list the agent's devices and what is done with each data item")
	current = sub.add_parser("current", help="print the events the current values would make; post nothing")
	run = sub.add_parser("run", help="follow the agent and post events to FoaMES")
	run.add_argument("--site", help="the FoaMES site URL (https://, or http:// to this computer)")
	run.add_argument("--checkpoint", help="JSON file that remembers the agent instance and next sequence")
	run.add_argument("--interval", type=float, default=2.0, help="seconds between sample reads (default 2)")
	run.add_argument("--once", action="store_true", help="read once (snapshot or one sample pass) and stop")
	run.add_argument("--dry-run", action="store_true", help="print the events as JSON Lines; post nothing")
	for p in (probe, current, run):
		p.add_argument("--config", required=True, help="the JSON configuration")
		p.add_argument("-v", "--verbose", action="store_true")
	return parser


def main(argv=None, *, env=None, opener=None, sender=None, out=None, sleep=time.sleep, passes=None) -> int:
	args = build_parser().parse_args(argv)
	env = os.environ if env is None else env
	out = out or sys.stdout
	logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(message)s")
	try:
		poller = config.load(
			args.config,
			checkpoint=getattr(args, "checkpoint", None) if not getattr(args, "dry_run", False) else None,
			opener=opener,
		)
	except (MappingError, OSError) as e:
		print(f"configuration: {e}", file=sys.stderr)
		return 2
	try:
		if args.command == "probe":
			return _probe(poller, out)
		if args.command == "current":
			return _print(poller.read_current().events, out)
		return _run(args, poller, env, sender, out, sleep, passes)
	except (AgentError, SendError) as e:
		print(f"error: {e}", file=sys.stderr)
		return 1


def _print(events, out) -> int:
	for event in events:
		out.write(json.dumps(event, default=str) + "\n")
	print(f"{len(events)} events", file=sys.stderr)
	return 0


def _probe(poller, out) -> int:
	poller.load_devices()
	rules = poller.mapper_options.get("items") or []
	for name, device in poller.devices.items():
		mapper = poller.mappers.get(name)
		target = mapper.machine if mapper else "(skipped: no FoaMES machine)"
		out.write(f"{name} [{device.uuid}] -> {target}\n")
		for item in device.items.values():
			out.write(
				f"  {item.id:<24} {item.category:<9} {item.type:<22} {item.sub_type:<10} {_use(item, rules)}\n"
			)
	return 0


def _use(item, rules) -> str:
	if item.type in STATE_TYPES:
		return "state"
	if item.type == "PART_COUNT":
		return "count" if item.sub_type.upper() in ("", "ALL", "GOOD", "BAD", "FAILED") else "-"
	if item.category == "CONDITION":
		return "alarm / message"
	if item.type == "MESSAGE":
		return "message"
	for rule in rules:
		if rule.match in (item.id, item.name, item.type):
			return f"{rule.kind} {rule.name}"
	return "-"


def _run_problem(args, sender) -> str:
	if args.dry_run:
		return ""
	if not args.site and sender is None:
		return "--site is needed unless --dry-run is given"
	if not args.checkpoint:
		# Without it a restart would send raw part-count sums that FoaMES compares with the
		# running totals it already holds, and could store existing parts as new production.
		return "--checkpoint is needed unless --dry-run is given"
	return ""


def _run(args, poller, env, sender, out, sleep, passes) -> int:
	problem = _run_problem(args, sender)
	if problem:
		print(problem, file=sys.stderr)
		return 2
	if not args.dry_run:
		sender = sender or WebhookSender(args.site, env.get("FOAMES_WEBHOOK_SECRET", ""))
	log = logging.getLogger("foames_mtconnect")
	if not args.dry_run:
		_deliver_outbox(args, poller, sender, sleep, log)
	done = 0
	failures = 0
	result = poller.start()
	while True:
		try:
			if result.events:
				if args.dry_run:
					_print(result.events, out)
				else:
					poller.stage(result.events)
					_post(sender, result.events, log)
		except SendError as e:
			# Keep the events in memory and try them again before reading anything new.
			failures += 1
			if args.once or failures > 10:
				raise
			log.warning("%s; trying again", e)
			sleep(min(args.interval * 2**failures, 300))
			continue
		failures = 0
		if not args.dry_run:
			poller.commit()
		done += 1
		if args.once or (passes is not None and done >= passes):
			return 0
		if not result.more:
			sleep(args.interval)
		try:
			result = poller.poll()
		except AgentError as e:
			# The agent is unreachable for a moment (a restart, the network): wait and read again.
			log.warning("%s; reading again", e)
			result = type(result)()


def _post(sender, events, log) -> None:
	answer = sender.send(events)
	rejected = [r for r in answer["rejected"] if r.get("reason") != "duplicate event id"]
	for r in rejected[:20]:
		log.warning("FoaMES rejected an event: %s", r.get("reason"))
	if len(rejected) > 20:
		log.warning("FoaMES rejected %d more events in this batch", len(rejected) - 20)
	log.info("posted %d events, %d accepted", len(events), len(answer["accepted"]))


def _deliver_outbox(args, poller, sender, sleep, log) -> None:
	"""Post the batch an earlier run staged but never saw FoaMES confirm, before reading anything
	new. Its event ids are the ones first sent, so FoaMES rejects any it already holds."""
	pending = poller.checkpoint.pending
	if not pending:
		return
	log.warning(
		"sending %d events from a post that was not confirmed before the bridge stopped", len(pending)
	)
	failures = 0
	while True:
		try:
			_post(sender, pending, log)
			break
		except SendError as e:
			failures += 1
			if args.once or failures > 10:
				raise
			log.warning("%s; trying again", e)
			sleep(min(args.interval * 2**failures, 300))
	poller.checkpoint.clear_pending()


if __name__ == "__main__":
	sys.exit(main())
