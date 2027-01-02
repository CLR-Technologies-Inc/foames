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

# Shared helpers for the demo scripts.

log() { printf '\n==> %s\n' "$*"; }

site_dir() { printf '%s/sites/%s' "$BENCH_DIR" "$SITE_NAME"; }

# A key of the site's site_config.json.
site_config() {
	python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' \
		"$(site_dir)/site_config.json" "$1"
}

# Turns Frappe's maintenance mode on (1) or off (0) by writing site_config.json directly, the same
# key bench set-maintenance-mode writes. It needs no database, so it works on a half-restored site.
maintenance_mode() {
	python3 - "$(site_dir)/site_config.json" "$1" <<'PY'
import json
import os
import sys

path, value = sys.argv[1], int(sys.argv[2])
with open(path) as handle:
	config = json.load(handle)
config["maintenance_mode"] = value
tmp = "%s.%d.tmp" % (path, os.getpid())
with open(tmp, "w") as handle:
	json.dump(config, handle, indent=1, sort_keys=True)
os.replace(tmp, path)
PY
}

# While this file exists, nginx answers visitors with 503 at once (see nginx.conf.template).
reset_gate() { printf '%s/demo-resetting' "$(site_dir)"; }

db_root() {
	MYSQL_PWD="$DB_ROOT_PASSWORD" mariadb --host "$DB_HOST" --user root --skip-ssl "$@"
}

# Locks (lock) or unlocks (unlock) the site's database account. A locked account opens no new
# connections, so no request or background job can reach the database while a reset replaces it.
# Frappe creates the account with the database's name, for any host ('%').
site_db_account() {
	local db="$1" action
	case "$2" in
		lock) action="ACCOUNT LOCK" ;;
		unlock) action="ACCOUNT UNLOCK" ;;
		*) echo "site_db_account: lock or unlock, got '$2'" >&2; return 2 ;;
	esac
	db_root -e "ALTER USER IF EXISTS '$db'@'%' $action;"
}

# Stops all application work on the site database before a reset replaces it: waits up to $2
# seconds for statements already running to finish, locks the site's account so nothing connects
# again, then ends every connection the account still holds. A request or job paused between
# statements fails at its next one; with the nginx gate and maintenance mode on, nothing retries.
drain_db() {
	local db="$1" limit="$2" busy=0 ids
	local mine="USER = '$db' AND ID <> CONNECTION_ID()"
	for _ in $(seq 1 "$limit"); do
		busy="$(db_root -N -e "SELECT COUNT(*) FROM information_schema.PROCESSLIST WHERE $mine AND COMMAND <> 'Sleep'")"
		[[ "$busy" == 0 ]] && break
		sleep 1
	done
	if [[ "$busy" != 0 ]]; then
		log "$busy statement(s) still running on $db after ${limit}s; ending them"
	fi
	site_db_account "$db" lock
	ids="$(db_root -N -e "SELECT ID FROM information_schema.PROCESSLIST WHERE $mine")"
	for id in $ids; do
		db_root -e "KILL CONNECTION $id" 2>/dev/null || true
	done
	if [[ -n "$(db_root -N -e "SELECT ID FROM information_schema.PROCESSLIST WHERE $mine")" ]]; then
		echo "Connections to $db remain after the drain" >&2
		return 1
	fi
}

# Waits up to $1 seconds until every background-job service that is up (its state file refreshed
# in the last 10 seconds, see outside-resets.sh) reports that its jobs are stopped.
wait_for_jobs_paused() {
	local limit="$1" waiting f
	for _ in $(seq 1 "$limit"); do
		waiting=""
		for f in "$(site_dir)"/locks/jobs-*; do
			[[ -f "$f" && "$f" != *.tmp.* ]] || continue
			if [[ "$(cat "$f" 2>/dev/null)" != paused ]] \
				&& (($(date +%s) - $(stat -c %Y "$f") <= 10)); then
				waiting+=" ${f##*/jobs-}"
			fi
		done
		[[ -z "$waiting" ]] && return 0
		sleep 1
	done
	echo "Background jobs still running after ${limit}s:$waiting" >&2
	return 1
}

wait_for_db() {
	log "Waiting for MariaDB at $DB_HOST"
	for _ in $(seq 1 90); do
		if db_root -e "select 1" >/dev/null 2>&1; then
			return 0
		fi
		sleep 2
	done
	echo "MariaDB did not answer at $DB_HOST" >&2
	return 1
}

# Used by the scripts that source this file.
export SEED_DIR=/home/frappe/seed
export SEED_SQL="$SEED_DIR/seed.sql.gz"
export SEED_FILES="$SEED_DIR/files.tar.gz"
export SEED_REVISION="$SEED_DIR/revision"
