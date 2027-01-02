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
