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
# Run as root, from a clone of the foames repository (host/cloud-init.yaml does both):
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
	sed -i "s|^DB_ROOT_PASSWORD=.*|DB_ROOT_PASSWORD=$(openssl rand -hex 32)|" .env
	sed -i "s|^DEMO_URL=.*|DEMO_URL=${DEMO_URL:-https://demo.foames.ai}|" .env
fi
chmod 600 .env
sed -i "s|^FOAMES_DEMO_REVISION=.*|FOAMES_DEMO_REVISION=$revision|" .env
sed -i "s|^TUNNEL_TOKEN=.*|TUNNEL_TOKEN=$token|" .env

log "Building and starting the demo at revision $revision (the first build takes a while)"
docker compose --profile tunnel up -d --build --remove-orphans
docker image prune -f >/dev/null

log "Started. Follow the first start with: cd $DEMO_DIR && docker compose logs -f init"
