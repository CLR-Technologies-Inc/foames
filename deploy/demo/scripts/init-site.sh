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

# Creates the demo site, loads the coffee records and keeps a copy of that state as the seed that
# every reset returns to. Runs once per stack start (compose service "init"). When the site and the
# seed already match this image's revision it does nothing; after an image update it builds both
# again from scratch, because demo data is disposable.
set -euo pipefail
# shellcheck source=lib.sh
source /usr/local/share/foames-demo/lib.sh

cd "$BENCH_DIR"
REVISION="${FOAMES_DEMO_REVISION:-dev}"

wait_for_db

if [[ -f "$(site_dir)/site_config.json" && -f "$SEED_SQL" ]] \
	&& [[ "$(cat "$SEED_REVISION" 2>/dev/null)" == "$REVISION" ]]; then
	log "Site $SITE_NAME and its seed match revision $REVISION"
	exit 0
fi

if [[ -f "$(site_dir)/site_config.json" ]]; then
	log "Removing the site built from an earlier revision"
	old_db="$(site_config db_name)"
	db_root -e "DROP DATABASE IF EXISTS \`$old_db\`; DROP USER IF EXISTS '$old_db'@'%';"
fi
# The site directory is a volume mount point: empty it rather than remove it.
find "$(site_dir)" -mindepth 1 -delete
rm -f "$SEED_SQL" "$SEED_FILES" "$SEED_REVISION"

log "Creating site $SITE_NAME"
# The Administrator password is random and kept nowhere: the account signs in only from the server
# itself, and `bench --site $SITE_NAME set-admin-password` sets a new one when an operator needs it.
admin_password="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
bench new-site "$SITE_NAME" \
	--force \
	--db-root-username root \
	--db-root-password "$DB_ROOT_PASSWORD" \
	--admin-password "$admin_password" \
	--mariadb-user-host-login-scope='%' \
	--install-app foames \
	--install-app foames_demo
unset admin_password

log "Applying the demo configuration"
bench --site "$SITE_NAME" execute foames_demo.lockdown.write_site_config
bench --site "$SITE_NAME" enable-scheduler

log "Loading the coffee records"
bench --site "$SITE_NAME" execute foames_demo.coffee.seed
bench --site "$SITE_NAME" clear-cache

log "Saving the seed"
db_name="$(site_config db_name)"
MYSQL_PWD="$DB_ROOT_PASSWORD" mariadb-dump --host "$DB_HOST" --user root --skip-ssl \
	--single-transaction --quick --routines --events "$db_name" | gzip > "$SEED_SQL.tmp"
mv "$SEED_SQL.tmp" "$SEED_SQL"
tar -C "$(site_dir)" -czf "$SEED_FILES" public/files private/files
echo "$REVISION" > "$SEED_REVISION"

log "Demo site $SITE_NAME is ready (revision $REVISION)"
