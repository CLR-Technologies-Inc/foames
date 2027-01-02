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

# Returns the demo to its seed: the database, uploaded files, caches, queued jobs and sessions.
# Then re-records the packaging line's replay window so it ends now. Visitors are signed out.
set -euo pipefail
# shellcheck source=lib.sh
source /usr/local/share/foames-demo/lib.sh

cd "$BENCH_DIR"

if [[ ! -f "$SEED_SQL" || ! -f "$(site_dir)/site_config.json" ]]; then
	echo "No seed yet; the init service creates it" >&2
	exit 1
fi

# One reset at a time: a manual reset waits for a scheduled one (or its retry) to finish.
mkdir -p "$(site_dir)/locks"
exec 9>"$(site_dir)/locks/demo-reset.lock"
flock -w 1800 9

# A damaged seed stops the reset before anything is dropped.
gzip -t "$SEED_SQL" "$SEED_FILES"

log "Resetting $SITE_NAME to its seed"
# The gate file makes nginx answer visitors with 503 at once; Frappe's maintenance flag covers
# anything that reaches the app while its configuration cache catches up. Both are written
# straight to disk, since a retry after a failed restore has no working database to boot the
# site from. They stay in place if any step below fails, as does the database account lock, so
# visitors never reach a half-restored database; reset-loop.sh tries again shortly.
touch "$(reset_gate)"
maintenance_mode 1
db_name="$(site_config db_name)"
# From here on the site's database account opens no new connection, so nothing that the steps
# below miss can reach the database until the seed is back.
site_db_account "$db_name" lock
# The worker and scheduler containers check the gate every second, kill their job processes
# (outside-resets.sh) and report back; the drop waits for that, so no job, one waiting to retry
# included, outlives this point. If one does not report, the reset stops with the gate closed.
wait_for_jobs_paused 60
# Statements already running finish, then the account's remaining connections are ended, so no
# request or job touches the database while it is replaced.
drain_db "$db_name" 130
# The site's database user keeps its grant on the schema when the schema is dropped.
db_root -e "DROP DATABASE IF EXISTS \`$db_name\`; CREATE DATABASE \`$db_name\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
gunzip -c "$SEED_SQL" | db_root "$db_name"

find "$(site_dir)/public/files" "$(site_dir)/private/files" -mindepth 1 -delete
tar -C "$(site_dir)" -xzf "$SEED_FILES"

# Caches, locks, sessions and queued jobs all live in Redis.
redis-cli -u "$REDIS_CACHE" FLUSHALL >/dev/null
redis-cli -u "$REDIS_QUEUE" FLUSHALL >/dev/null

# The seed is in place and no job is queued; the app may connect again (the gate stays closed).
site_db_account "$db_name" unlock

bench --site "$SITE_NAME" execute foames_demo.coffee.refresh_replay
maintenance_mode 0
rm -f "$(reset_gate)"
log "Reset complete at $(date -u +%Y-%m-%dT%H:%M:%SZ)"
