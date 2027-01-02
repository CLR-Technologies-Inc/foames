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
# reset-site.sh closes the gate, the process and everything it started are killed at once, jobs
# waiting to retry included, and it starts again once the gate opens. So no job from before a reset
# can touch the restored seed. Redis is flushed during the reset, so a killed job is not re-run.
set -uo pipefail
# shellcheck source=lib.sh
source /usr/local/share/foames-demo/lib.sh

child=""
stop() {
	[[ -n "$child" ]] && kill -TERM -- "-$child" 2>/dev/null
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
			kill -KILL -- "-$child" 2>/dev/null
			break
		fi
		sleep 1
	done
	wait "$child" 2>/dev/null
	child=""
	# A process that ended on its own (not for a reset) is restarted after a pause.
	[[ -f "$(reset_gate)" ]] || sleep 5
done
