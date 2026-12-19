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

"""Write sorting-line-capture.jsonl: a SYNTHETIC capture of the colour sorting line's PLC variables.

It is not recorded from the simulator. It is made here, from a seeded random generator, with the
same variables and behaviour as examples/open-industry-sorting-line/program.st, so the bridge, the
tests and a demo site can run end to end without the simulator's desktop app. Record a real one
with `python -m foames_open_industry capture` and replay that instead whenever you can.

	python examples/make_capture.py > examples/sorting-line-capture.jsonl

The twelve minutes it covers, in simulated time from 14:00:00 UTC on 2026-11-30:

- 0:00-0:05 stopped (every variable out of service), then Play and Start;
- a box every 2.0 s, about one in seven red and diverted to the reject spur;
- 6:00 a box jams at the photo eye: JamAlarm and Down until Reset at 7:00;
- 9:00 the belt is slowed, so the gap between boxes grows to about 2.3 s;
- 11:00 Stop for 20 s, then Play: the simulator restarts every count at 0.
"""

from __future__ import annotations

import json
import math
import random
import sys
from datetime import datetime, timedelta, timezone

START = datetime(2026, 11, 30, 14, 0, 0, tzinfo=timezone.utc)
STEP = 0.5  # seconds between snapshots, the bridge's poll in the example config


def main(out=sys.stdout, seed: int = 61131) -> None:
	rng = random.Random(seed)
	values = {
		"Main.LineState": 0,
		"Main.GoodOut": 0,
		"Main.RejectOut": 0,
		"Main.Strokes.CV": 0,
		"Main.LastGap": 0.0,
		"Main.GapSeq": 0,
		"Main.JamAlarm": False,
	}
	written: dict = {}
	status_written = None
	next_box, last_exit = 5.5, None
	pending_reject: list[float] = []
	t = 0.0
	while t <= 720.0:
		jammed = 362.0 <= t < 420.0
		stopped = t < 5.0 or 660.0 <= t < 680.0
		if math.isclose(t, 680.0):  # Play again: the scene and the program start from zero
			for key in ("Main.GoodOut", "Main.RejectOut", "Main.Strokes.CV", "Main.GapSeq"):
				values[key] = 0
			values["Main.LastGap"] = 0.0
			last_exit, next_box = None, t + 0.5
		status = "stopped" if stopped else "running"
		if not stopped:
			values["Main.JamAlarm"] = jammed
			values["Main.LineState"] = 2 if jammed else 1
			pitch = 2.3 if t >= 540.0 else 2.0
			while not jammed and next_box <= t:
				# every box passes the diverter eye, where the gap is timed
				if last_exit is not None:
					gap = (next_box - last_exit) + rng.gauss(0, 0.04)
					values["Main.LastGap"] = round(round(gap * 60.0) * 1000.0 / 60.0, 3)  # whole 60 Hz steps
					values["Main.GapSeq"] += 1
				last_exit = next_box
				if rng.random() < 0.15:
					values["Main.Strokes.CV"] += 1
					pending_reject.append(t + 1.5)
				else:
					values["Main.GoodOut"] += 1
				next_box += pitch
			if jammed:
				next_box = max(next_box, 420.5)
			while pending_reject and pending_reject[0] <= t:
				pending_reject.pop(0)
				values["Main.RejectOut"] += 1
		row: dict[str, object] = {
			"t": (START + timedelta(seconds=t)).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
			"status": status,
		}
		if status == "running":
			changed = {
				k: v
				for k, v in values.items()
				if written.get(k, object()) != v or status_written != "running"
			}
			if changed:
				row["values"] = changed
			written = dict(values)
		if status != status_written or "values" in row:
			out.write(json.dumps(row, separators=(",", ":")) + "\n")
		status_written = status
		t = round(t + STEP, 3)


if __name__ == "__main__":
	main()
