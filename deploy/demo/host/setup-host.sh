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

# Prepares a fresh Ubuntu 24.04 server (x86-64 or Arm) and starts the public demo on it.
# Run as root, from a clone of the foames repository (host/cloud-init.cfg does both):
#
#   sudo TUNNEL_TOKEN=<token> bash deploy/demo/host/setup-host.sh
#
# The tunnel token may instead be in /etc/foames-demo/tunnel-token. Safe to run again: it keeps an
# existing .env and its database password, moves the checkout to FOAMES_REF and rebuilds.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
DEMO_DIR="$REPO_DIR/deploy/demo"
FOAMES_REF="${FOAMES_REF:-}"
TOKEN_FILE=/etc/foames-demo/tunnel-token

log() { printf '\n==> %s\n' "$*"; }

# Sets KEY=value in .env, reading the value from the environment variable VALUE. Secrets then
# never appear in a process's arguments, which any local user can read.
set_env() {
	KEY="$1" python3 - .env <<'PY'
import os
import sys

path, key, value = sys.argv[1], os.environ["KEY"], os.environ["VALUE"]
with open(path, encoding="utf-8") as handle:
	lines = handle.read().splitlines()
lines = [line for line in lines if not line.startswith(key + "=")] + [key + "=" + value]
with open(path + ".tmp", "w", encoding="utf-8") as handle:
	handle.write("\n".join(lines) + "\n")
os.chmod(path + ".tmp", 0o600)
os.replace(path + ".tmp", path)
PY
}

log "Installing Docker from the Ubuntu archive"
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends docker.io docker-compose-v2 git unattended-upgrades
systemctl enable --now docker

# Frappe's asset build and MariaDB like headroom; swap keeps a small server from running out.
if ! swapon --show | grep -q .; then
	log "Adding a 4 GB swap file"
	fallocate -l 4G /swapfile
	chmod 600 /swapfile
	mkswap /swapfile
	swapon /swapfile
	grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

if [[ -n "$FOAMES_REF" ]]; then
	log "Checking out $FOAMES_REF"
	git -C "$REPO_DIR" fetch --depth 1 origin "$FOAMES_REF"
	git -C "$REPO_DIR" checkout --detach FETCH_HEAD
fi
revision="$(git -C "$REPO_DIR" rev-parse HEAD)"

token="${TUNNEL_TOKEN:-}"
if [[ -z "$token" && -f "$TOKEN_FILE" ]]; then
	token="$(tr -d '[:space:]' < "$TOKEN_FILE")"
fi
if [[ -z "$token" && -f "$DEMO_DIR/.env" ]]; then
	# An update on a running server reuses the token saved at install.
	token="$(sed -n 's/^TUNNEL_TOKEN=//p' "$DEMO_DIR/.env" | tail -n 1)"
fi
if [[ -z "$token" || "$token" = PASTE_* ]]; then
	echo "No Cloudflare Tunnel token: set TUNNEL_TOKEN or write it to $TOKEN_FILE" >&2
	exit 1
fi

cd "$DEMO_DIR"
if [[ ! -f .env ]]; then
	log "Writing .env with a new database password"
	umask 077
	cp .env.example .env
	VALUE="$(openssl rand -hex 32)" set_env DB_ROOT_PASSWORD
	VALUE="${DEMO_URL:-https://demo.foames.ai}" set_env DEMO_URL
fi
chmod 600 .env
VALUE="$revision" set_env FOAMES_DEMO_REVISION
VALUE="$token" set_env TUNNEL_TOKEN

log "Building and starting the demo at revision $revision (the first build takes a while)"
docker compose --profile tunnel up -d --build --remove-orphans
docker image prune -f >/dev/null

log "Started. Follow the first start with: cd $DEMO_DIR && docker compose logs -f init"
