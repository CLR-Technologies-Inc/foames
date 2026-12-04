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

"""Read the Open Industry Project simulator and post what it shows to FoaMES. Read-only.

	python -m foames_open_industry check    --config sorting-line.json
	python -m foames_open_industry run      --config sorting-line.json --dry-run
	python -m foames_open_industry run      --config sorting-line.json --site https://foames.example.com
	python -m foames_open_industry capture  --config sorting-line.json --out run.jsonl --duration 600
	python -m foames_open_industry replay   --config sorting-line.json --capture run.jsonl --site ...
	python -m foames_open_industry node-map --config sorting-line.json
	python -m foames_open_industry topology --config sorting-line.json --site ...

The webhook secret is read from FOAMES_WEBHOOK_SECRET, the topology API key and secret from
FOAMES_API_KEY and FOAMES_API_SECRET, and an MQTT broker password from FOAMES_OIP_MQTT_PASSWORD,
so none appears in a file, the shell history or the process list. The bridge never writes a
variable in the simulator.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import math
import os
import signal
import sys
import time

from foames_open_industry import config as config_module
from foames_open_industry.mapping import MappingError
from foames_open_industry.sender import SendError, WebhookSender, post_topology
from foames_open_industry.sources import ReplaySource, SourceError, capture_line, is_loopback

log = logging.getLogger("foames_open_industry")


DUPLICATE = "duplicate event id"


def _seconds(text: str) -> float:
	"""A --duration: a finite number of seconds above 0."""
	try:
		value = float(text)
	except ValueError:
		raise argparse.ArgumentTypeError(f"not a number of seconds: {text!r}") from None
	if not math.isfinite(value) or value <= 0:
		raise argparse.ArgumentTypeError(f"must be a number of seconds above 0, not {text!r}")
	return value


def build_parser() -> argparse.ArgumentParser:
	parser = argparse.ArgumentParser(
		prog="python -m foames_open_industry", description=__doc__.splitlines()[0]
	)
	sub = parser.add_subparsers(dest="command", required=True)
	check = sub.add_parser("check", help="check the configuration and list what is read")
	run = sub.add_parser("run", help="follow the simulator and post events to FoaMES")
	run.add_argument(
		"--duration",
		type=_seconds,
		metavar="SECONDS",
		help="stop after this long (default: run until stopped)",
	)
	capture = sub.add_parser("capture", help="record the simulator's values to a JSON Lines capture")
	capture.add_argument("--out", required=True)
	capture.add_argument("--duration", type=_seconds, default=600, metavar="SECONDS", help="default 600")
	replay = sub.add_parser("replay", help="post the events a capture gives, as if live")
	replay.add_argument("--capture", required=True)
	node_map = sub.add_parser("node-map", help="print Node Map rows for FoaMES's own OPC UA gateway")
	topology = sub.add_parser("topology", help="send (or print) the topology report")
	topology.add_argument("--provider", help="default open-industry-<source name>")
	topology.add_argument("--tenant", help="the topology tenant the simulator belongs to")
	topology.add_argument(
		"--retire-missing",
		action="store_true",
		help="retire what this provider reported before and no longer lists (off by default)",
	)
	for p in (run, replay, topology):
		p.add_argument("--site", help="the FoaMES site URL; leave it out to print instead of posting")
		p.add_argument("--dry-run", action="store_true", help="print what would be posted and post nothing")
	for p in (check, run, capture, replay, node_map, topology):
		p.add_argument("--config", required=True, help="the bridge's JSON configuration")
		p.add_argument("-v", "--verbose", action="store_true")
	return parser


def main(argv=None) -> int:
	args = build_parser().parse_args(argv)
	logging.basicConfig(
		level=logging.DEBUG if args.verbose else logging.INFO, format="%(levelname)s %(message)s"
	)
	try:
		cfg = config_module.load(args.config)
		return COMMANDS[args.command](cfg, args)
	except (MappingError, SourceError, SendError) as e:
		print(f"error: {e}", file=sys.stderr)
		return 2
	except KeyboardInterrupt:
		return 130


def cmd_check(cfg, _args) -> int:
	print(f"source {cfg.name}: {cfg.type} at {cfg.endpoint}")
	if not is_loopback(cfg.endpoint):
		print(
			"note: the simulator's OPC UA server is unsecured (policy None, anonymous); "
			"reach it only on a closed test network",
			file=sys.stderr,
		)
	for m in cfg.mappings:
		extra = f" sampled on {m.sample_on}" if m.sample_on else ""
		print(f"  {m.tag} -> {m.machine} {m.type} {m.counter or m.name or ''}{extra}".rstrip())
	return 0


def _sender(site: str | None, dry_run: bool):
	if dry_run or not site:
		return None
	return WebhookSender(site, os.environ.get("FOAMES_WEBHOOK_SECRET", ""))


def _emit(events, sender, totals) -> None:
	if not events:
		return
	if sender is None:
		for e in events:
			print(json.dumps(e, separators=(",", ":")))
	else:
		result = sender.send(events)
		rejected = result.get("rejected") or []
		totals["accepted"] += len(result.get("accepted") or [])
		totals["rejected"] += len(rejected)
		for r in rejected:
			if (r or {}).get("reason") != DUPLICATE:
				totals["failed"] += 1
				log.warning(
					"FoaMES rejected %s: %s",
					((r or {}).get("event") or {}).get("id"),
					(r or {}).get("reason"),
				)
	totals["events"] += len(events)


def _new_totals() -> dict:
	return {"events": 0, "accepted": 0, "rejected": 0, "failed": 0}


def _finish(totals) -> int:
	"""Log the totals; 1 when FoaMES rejected an event for a reason other than a duplicate id."""
	log.info("%(events)d events, %(accepted)d accepted, %(rejected)d rejected", totals)
	return 1 if totals["failed"] else 0


def _flush_notes(mapper) -> None:
	for note in mapper.notes:
		log.info(note)
	mapper.notes.clear()


def _follow(cfg, on_snapshot, done) -> None:
	"""Take a snapshot every poll interval and hand it to `on_snapshot` until `done()`."""
	if cfg.type == "opcua":

		async def loop():
			# asyncio.run turns Ctrl+C into a task cancel that waits for the next await, so a
			# post (synchronous, with its retry waits) would run on. Raise it where it lands,
			# as the synchronous loop below does; asyncio.run puts its own handler back after.
			signal.signal(signal.SIGINT, signal.default_int_handler)
			source = cfg.build_source()
			try:
				while not done():
					on_snapshot(await source.snapshot())
					await asyncio.sleep(cfg.poll_seconds)
			finally:
				await source.close()

		asyncio.run(loop())
		return
	source = cfg.build_source()
	try:
		while not done():
			on_snapshot(source.snapshot())
			time.sleep(cfg.poll_seconds)
	finally:
		source.close()


def _until(seconds):
	deadline = time.monotonic() + seconds if seconds is not None else None
	return lambda: deadline is not None and time.monotonic() >= deadline


def cmd_run(cfg, args) -> int:
	mapper, sender = cfg.mapper(), _sender(args.site, args.dry_run)
	totals = _new_totals()
	posting = {"now": False}

	def post(snapshot):
		posting["now"] = True
		_emit(mapper.events(snapshot), sender, totals)
		posting["now"] = False
		_flush_notes(mapper)

	try:
		_follow(cfg, post, _until(args.duration))
	except KeyboardInterrupt:
		if posting["now"]:
			_finish(totals)
			log.error(
				"interrupted while posting: FoaMES may not have stored the last batch; nothing more sent"
			)
			return 1
		# otherwise the usual way to end a run: post what is still held, below
	# Only after a normal end: after a failed post, posting more would hide that error.
	_emit(mapper.flush(), sender, totals)
	return _finish(totals)


def cmd_capture(cfg, args) -> int:
	state = {"previous": None, "lines": 0}
	path = args.out
	with open(path, "w", encoding="utf-8") as out:  # nosemgrep  # NOSONAR -- the operator's own path

		def write(snapshot):
			line, state["previous"] = capture_line(snapshot, state["previous"])
			out.write(line + "\n")
			state["lines"] += 1

		_follow(cfg, write, _until(args.duration))
	log.info("%d snapshots written to %s", state["lines"], args.out)
	return 0


def cmd_replay(cfg, args) -> int:
	mapper, sender = cfg.mapper(), _sender(args.site, args.dry_run)
	totals = _new_totals()
	for snapshot in ReplaySource(args.capture).snapshots():
		_emit(mapper.events(snapshot), sender, totals)
	_emit(mapper.flush(), sender, totals)
	_flush_notes(mapper)
	return _finish(totals)


def cmd_node_map(cfg, _args) -> int:
	print(json.dumps(cfg.node_map(), indent=1))
	if cfg.skipped_node_map:
		print(
			"left out (the built-in gateway cannot scale, sample or edge-trigger them; use this bridge): "
			+ ", ".join(cfg.skipped_node_map),
			file=sys.stderr,
		)
	return 0


def cmd_topology(cfg, args) -> int:
	report = cfg.topology_report(
		provider=args.provider, tenant=args.tenant, retire_missing=args.retire_missing
	)
	if args.dry_run or not args.site:
		print(json.dumps(report, indent=1))
		return 0
	result = post_topology(
		report, args.site, os.environ.get("FOAMES_API_KEY", ""), os.environ.get("FOAMES_API_SECRET", "")
	)
	print(json.dumps(result, indent=1, default=str))
	return 1 if result.get("rejected") else 0


COMMANDS = {
	"check": cmd_check,
	"run": cmd_run,
	"capture": cmd_capture,
	"replay": cmd_replay,
	"node-map": cmd_node_map,
	"topology": cmd_topology,
}


if __name__ == "__main__":
	sys.exit(main())
