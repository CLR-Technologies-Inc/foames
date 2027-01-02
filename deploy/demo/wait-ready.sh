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

# Waits until the demo answers through its frontend, or fails early when the init service failed.
#   ./wait-ready.sh [seconds]     (default 1800; the first start builds the site)
set -euo pipefail
cd "$(dirname "$0")"

limit="${1:-1800}"
port="$(sed -n 's/^DEMO_PORT=//p' .env 2>/dev/null || true)"
url="http://127.0.0.1:${port:-8080}"
deadline=$((SECONDS + limit))

# Probes one URL with a request bounded by the time left, so a stalled connection cannot outlast
# the deadline. Fails without a request once the deadline has passed.
probe() {
	local left=$((deadline - SECONDS))
	((left > 0)) || return 1
	curl -fsS -o /dev/null --connect-timeout $((left < 5 ? left : 5)) --max-time $((left < 20 ? left : 20)) "$1"
}

while ((SECONDS < deadline)); do
	init_id="$(docker compose ps -a -q init)"
	if [[ -n "$init_id" ]]; then
		state="$(docker inspect -f '{{.State.Status}} {{.State.ExitCode}}' "$init_id")"
		if [[ "$state" = exited* && "$state" != "exited 0" ]]; then
			echo "The init service failed ($state):" >&2
			docker compose logs --no-color --tail 200 init >&2
			exit 1
		fi
	fi
	if probe "$url/healthz" && probe "$url/api/method/ping" && ((SECONDS <= deadline)); then
		echo "The demo answers at $url"
		exit 0
	fi
	sleep 10
done
echo "The demo did not answer at $url within $limit seconds" >&2
docker compose ps -a >&2
exit 1
