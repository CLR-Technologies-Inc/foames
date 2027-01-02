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
# horses and jobs waiting to retry included) are killed at once, and it starts again once the gate opens. So no job from before a reset
# can touch the restored seed. Redis is flushed during the reset, so a killed job is not re-run.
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

session, sig = int(sys.argv[1]), getattr(signal, "SIG" + sys.argv[2])
for entry in os.listdir("/proc"):
	if not entry.isdigit():
		continue
	try:
		with open("/proc/%s/stat" % entry) as handle:
			fields = handle.read().rsplit(")", 1)[1].split()
		if int(fields[3]) == session:
			os.kill(int(entry), sig)
	except (OSError, IndexError, ValueError):
		pass
PY
}

child=""
stop() {
	[[ -n "$child" ]] && signal_session "$child" TERM
	wait
	exit 0
}
trap stop TERM INT

while true; do
	while [[ -f "$(reset_gate)" ]]; do
		sleep 1
	done
	setsid "$@" &
	child=$!
	while kill -0 "$child" 2>/dev/null; do
		if [[ -f "$(reset_gate)" ]]; then
			log "Reset in progress: stopping $1"
			signal_session "$child" KILL
			break
		fi
		sleep 1
	done
	wait "$child" 2>/dev/null
	# Whatever of the session outlived its leader (a work horse, say) goes too.
	signal_session "$child" KILL
	child=""
	# A process that ended on its own (not for a reset) is restarted after a pause.
	[[ -f "$(reset_gate)" ]] || sleep 5
done
