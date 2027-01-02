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

# Resets the demo every DEMO_RESET_HOURS hours, on the hour in UTC (every 6 hours: 00:00, 06:00,
# 12:00 and 18:00 UTC). A failed reset is retried every five minutes, up to six attempts.
set -uo pipefail

hours="${DEMO_RESET_HOURS:-6}"
case "$hours" in
	'' | 0* | *[!0-9]*)
		echo "DEMO_RESET_HOURS must be a whole number of hours, got '$hours'" >&2
		exit 1
		;;
esac
interval=$((hours * 3600))

# shellcheck source=lib.sh
source /usr/local/share/foames-demo/lib.sh

# Runs a reset, retrying every five minutes up to six times. A failed reset leaves the site gated,
# in maintenance and with its database account locked until one succeeds.
reset_with_retries() {
	for attempt in 1 2 3 4 5 6; do
		if /usr/local/share/foames-demo/reset-site.sh; then
			return 0
		fi
		echo "Reset attempt $attempt failed" >&2
		[[ "$attempt" -lt 6 ]] && sleep 300
	done
	return 1
}

# A reset that failed before the stack restarted left the gate closed: finish it now.
if [[ -f "$(reset_gate)" ]]; then
	echo "The last reset did not finish; resetting now"
	reset_with_retries || true
fi

while true; do
	now="$(date +%s)"
	next=$(((now / interval + 1) * interval))
	echo "Next reset at $(date -u -d "@$next" +%Y-%m-%dT%H:%M:%SZ)"
	sleep $((next - now))
	reset_with_retries || true
done
