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

# One image, one role per container: entrypoint.sh <init|web|worker|scheduler|frontend|reset-loop|reset>.
#
# Environment (compose.yaml): SITE_NAME, DB_HOST, DB_ROOT_PASSWORD, REDIS_CACHE, REDIS_QUEUE, DEMO_URL,
# DEMO_RESET_HOURS, DEMO_TIME_ZONE, DEMO_UPLOAD_LIMIT, DEMO_RATE_PER_SECOND, DEMO_BURST.
set -euo pipefail

export BENCH_DIR=/home/frappe/frappe-bench
export SITE_NAME="${SITE_NAME:-demo.foames.ai}"
export DB_HOST="${DB_HOST:-mariadb}"
export REDIS_CACHE="${REDIS_CACHE:-redis://redis-cache:6379}"
export REDIS_QUEUE="${REDIS_QUEUE:-redis://redis-queue:6379}"
HERE=/usr/local/share/foames-demo

cd "$BENCH_DIR"

# Frappe reads the services from common_site_config.json. The image's copy is written from the
# environment at every start, so the image itself carries no host names or settings.
python3 - <<'PY'
import json, os
config = {
    "db_host": os.environ["DB_HOST"],
    "db_port": 3306,
    "redis_cache": os.environ["REDIS_CACHE"],
    "redis_queue": os.environ["REDIS_QUEUE"],
    "redis_socketio": os.environ["REDIS_QUEUE"],
    "default_site": os.environ["SITE_NAME"],
    "serve_default_site": True,
    "webserver_port": 8000,
    "gunicorn_workers": 2,
    "background_workers": 1,
    "live_reload": False,
    "restart_supervisor_on_update": False,
    "restart_systemd_on_update": False,
}
with open("sites/common_site_config.json", "w", encoding="utf-8") as handle:
    json.dump(config, handle, indent=1)
with open("sites/currentsite.txt", "w", encoding="utf-8") as handle:
    handle.write(os.environ["SITE_NAME"])
PY

role="${1:-web}"
[[ $# -gt 0 ]] && shift

case "$role" in
	init)
		exec "$HERE/init-site.sh"
		;;
	web)
		exec gunicorn \
			--chdir="$BENCH_DIR/sites" \
			--bind=0.0.0.0:8000 \
			--workers="${DEMO_WEB_WORKERS:-2}" \
			--threads=4 \
			--worker-class=gthread \
			--worker-tmp-dir=/dev/shm \
			--timeout=120 \
			--max-requests=2000 \
			--max-requests-jitter=200 \
			--preload \
			frappe.app:application
		;;
	worker)
		exec "$HERE/outside-resets.sh" bench worker --queue short,default,long
		;;
	scheduler)
		exec "$HERE/outside-resets.sh" bench schedule
		;;
	frontend)
		export DEMO_UPLOAD_LIMIT="${DEMO_UPLOAD_LIMIT:-3m}"
		export DEMO_RATE_PER_SECOND="${DEMO_RATE_PER_SECOND:-10}"
		export DEMO_BURST="${DEMO_BURST:-40}"
		export DEMO_TUNNEL_IP="${DEMO_TUNNEL_IP:-172.30.53.10}"
		mkdir -p /tmp/nginx
		# Only these variables are replaced; nginx's own $variables stay as they are.
		# shellcheck disable=SC2016
		envsubst '${SITE_NAME} ${DEMO_UPLOAD_LIMIT} ${DEMO_RATE_PER_SECOND} ${DEMO_BURST} ${DEMO_TUNNEL_IP}' \
			< "$HERE/nginx.conf.template" > /tmp/nginx/nginx.conf
		nginx -t -c /tmp/nginx/nginx.conf
		exec nginx -g 'daemon off;' -c /tmp/nginx/nginx.conf
		;;
	reset-loop)
		exec "$HERE/reset-loop.sh"
		;;
	reset)
		exec "$HERE/reset-site.sh"
		;;
	*)
		exec "$role" "$@"
		;;
esac
