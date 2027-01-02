#!/usr/bin/env bash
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


# Runs a background-job process (worker or scheduler) only while no reset is in progress. When
# reset-site.sh closes the gate, the process and everything it started (its whole session, RQ work
# horses and jobs waiting to retry included) are killed at once and the reset is told so; the
# process starts again once the gate opens. So no job from before a reset can touch the restored
# seed. Redis is flushed during the reset, so a killed job is not re-run.
set -uo pipefail
# shellcheck source=lib.sh
source /usr/local/share/foames-demo/lib.sh

# Sends signal $2 to every process in session $1. setsid below gives the wrapped process its own
# session; RQ's work horse moves to a process group of its own but stays in that session.
signal_session() {
	python3 - "$1" "$2" <<'PY'
import os
import signal
import sys

session, sig = int(sys.argv[1]), int(getattr(signal, "SIG" + sys.argv[2], 0))
alive = 0
for entry in os.listdir("/proc"):
	if not entry.isdigit():
		continue
	try:
		with open("/proc/%s/stat" % entry) as handle:
			fields = handle.read().rsplit(")", 1)[1].split()
		if int(fields[3]) == session and fields[0] != "Z":
			os.kill(int(entry), sig)
			alive += 1
	except (OSError, IndexError, ValueError):
		pass
print(alive)
PY
}

# Kills the whole session and returns once none of it is left. Each pass kills every member it
# finds, so a process that joins the session after a pass (a work horse being forked) dies on the
# next one.
stop_session() {
	while [[ "$(signal_session "$1" KILL)" != 0 ]]; do
		sleep 0.2
	done
}

# reset-site.sh reads this file to learn that this service has no job running: "paused" once the
# session is gone, "running" (refreshed every second) otherwise. A container that is down leaves
# a stale file, which the reset ignores.
name="${2:-$1}"
state_file="$(site_dir)/locks/jobs-$name"
mkdir -p "$(site_dir)/locks"
report() {
	printf '%s\n' "$1" > "$state_file.tmp.$$" && mv -f "$state_file.tmp.$$" "$state_file"
}

child=""
stop() {
	[[ -n "$child" ]] && signal_session "$child" TERM >/dev/null
	wait
	exit 0
}
trap stop TERM INT

while true; do
	# "running" is written before the gate is checked, so a reset that closes the gate in between
	# waits for the next "paused" rather than trusting an older one.
	report running
	if [[ -f "$(reset_gate)" ]]; then
		report paused
		sleep 1
		continue
	fi
	setsid "$@" &
	child=$!
	while kill -0 "$child" 2>/dev/null; do
		if [[ -f "$(reset_gate)" ]]; then
			log "Reset in progress: stopping $name"
			break
		fi
		report running
		sleep 1
	done
	# The leader and whatever of its session outlived it (a work horse, say) are gone before the
	# reset hears "paused".
	stop_session "$child"
	wait "$child" 2>/dev/null
	child=""
	report paused
	# A process that ended on its own (not for a reset) is restarted after a pause.
	[[ -f "$(reset_gate)" ]] || sleep 5
done
