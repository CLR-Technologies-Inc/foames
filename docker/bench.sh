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

# Host-side entry point for the FoaMES Docker dev bench.
#
#   ./bench.sh up            build (or pull BENCH_IMAGE) the image, start MariaDB/Redis/bench, create the bench and site
#   ./bench.sh test [args]   run the tests (args go to `bench run-tests`, see scripts/run-tests.sh)
#   ./bench.sh bench <cmd>   run any bench command on the site, e.g. ./bench.sh bench migrate
#   ./bench.sh shell         open a shell in the bench directory
#   ./bench.sh serve         serve the site on http://localhost:8000 (Administrator / admin)
#   ./bench.sh logs          follow the service logs
#   ./bench.sh down          stop the services, keep the bench and the database
#   ./bench.sh reset         stop the services and delete the bench and database volumes
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

# Git Bash on Windows rewrites arguments that look like POSIX paths (the in-container script paths
# below) into Windows paths before Docker sees them. This turns that off for the docker calls.
export MSYS_NO_PATHCONV=1

# One set of containers and volumes per checkout, so two clones or worktrees never share a bench.
# .env or the environment can still pin a name.
if [[ -z "${COMPOSE_PROJECT_NAME:-}" ]] && ! grep -qE '^COMPOSE_PROJECT_NAME=.+' .env 2>/dev/null; then
	checkout="$(cd .. && pwd -P)"
	suffix="$(printf '%s' "$checkout" | cksum | cut -d' ' -f1)"
	export COMPOSE_PROJECT_NAME="foames-dev-$(basename "$checkout" | tr -c '[:lower:][:digit:]\n' '-' | tr '[:upper:]' '[:lower:]')-$suffix"
fi

# SITE_NAME and BENCH_DIR are set in the container's environment by docker-compose.yml.
in_bench() { docker compose exec bench "$@"; }
in_bench_dir() { in_bench bash -lc 'cd "$BENCH_DIR" && exec "$@"' bench "$@"; }  # skipcq: SH-2016 -- single quotes defer expansion to the inner bash inside the container

cmd="${1:-help}"
shift || true

case "$cmd" in
	up)
		# BENCH_IMAGE (environment or .env) names a published image, e.g.
		# ghcr.io/clr-technologies-inc/foames-dev-bench:0.3.0-frappe-v16: pull it instead of building.
		if [[ -n "${BENCH_IMAGE:-}" ]] || grep -qE '^BENCH_IMAGE=.+' .env 2>/dev/null; then
			docker compose pull bench
			docker compose up -d --no-build
		else
			docker compose up -d --build
		fi
		in_bench /usr/local/share/foames-bench/setup-bench.sh
		;;
	test)
		in_bench /usr/local/share/foames-bench/run-tests.sh "$@"
		;;
	bench)
		in_bench bash -lc 'cd "$BENCH_DIR" && exec bench --site "$SITE_NAME" "$@"' bench "$@"  # skipcq: SH-2016 -- single quotes defer expansion to the inner bash inside the container
		;;
	shell)
		in_bench_dir bash
		;;
	serve)
		in_bench bash -lc 'cd "$BENCH_DIR" && exec bench --site "$SITE_NAME" serve --port 8000'  # skipcq: SH-2016 -- single quotes defer expansion to the inner bash inside the container
		;;
	logs)
		docker compose logs -f "$@"
		;;
	down)
		docker compose down
		;;
	reset)
		docker compose down -v
		;;
	*)
		sed -n '2,12p' "$0"
		;;
esac
