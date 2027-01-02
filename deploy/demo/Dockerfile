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

# The public FoaMES demo: Frappe, FoaMES and the foames_demo app in one image, run by
# deploy/demo/compose.yaml as separate web, worker, scheduler, reset and frontend containers.
#
# Built from the repository root (compose.yaml sets the context):
#   docker build -f deploy/demo/Dockerfile -t foames-demo .
#
# The image holds no site, no password and no key. The site is created when the stack first starts,
# with passwords from the host's .env, and lives in volumes.
ARG PYTHON_VERSION=3.14
ARG NODE_VERSION=24
# The same reviewed manifest-list digests as the dev bench (docker/Dockerfile); both are multi-arch.
ARG NODE_DIGEST=sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202
ARG PYTHON_DIGEST=sha256:e49d39abd1c4bea92dcd5ef3fc2d7af4428bddae392507ab0e9fcca47dbe50d4

FROM node:${NODE_VERSION}-bookworm-slim@${NODE_DIGEST} AS node

# ---- build: the bench, with compilers and Node -------------------------------------------------
FROM python:${PYTHON_VERSION}-bookworm@${PYTHON_DIGEST} AS build

ARG FRAPPE_BRANCH=version-16
ENV DEBIAN_FRONTEND=noninteractive PIP_NO_CACHE_DIR=1 LANG=C.UTF-8

# skipcq: DOK-DL3008 -- packages track the pinned base image; apt version pins are not durable across base updates
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential ca-certificates default-libmysqlclient-dev git libffi-dev mariadb-client pkg-config \
    && rm -rf /var/lib/apt/lists/*

COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && npm install -g --ignore-scripts yarn@1.22.22

RUN pip install --only-binary :all: "pip==25.3" "frappe-bench==5.31.1" \
    && useradd --create-home --shell /bin/bash --uid 1000 frappe

USER frappe
WORKDIR /home/frappe
RUN bench init \
        --frappe-branch "$FRAPPE_BRANCH" \
        --python "$(command -v python3)" \
        --skip-redis-config-generation \
        --skip-assets \
        --no-backups \
        frappe-bench

WORKDIR /home/frappe/frappe-bench
# FoaMES with the coffee example its sample records come from, and the demo app.
COPY --chown=frappe:frappe pyproject.toml README.md LICENSE NOTICE apps/foames/
COPY --chown=frappe:frappe foames apps/foames/foames
COPY --chown=frappe:frappe examples/coffee apps/foames/examples/coffee
COPY --chown=frappe:frappe deploy/demo/foames_demo apps/foames_demo
RUN ./env/bin/pip install -e apps/foames -e apps/foames_demo \
    && printf 'frappe\nfoames\nfoames_demo\n' > sites/apps.txt \
    && bench build --production \
    && find apps -name node_modules -prune -exec rm -rf {} + \
    && rm -rf apps/*/.git ~/.cache

# ---- runtime: no compilers, no sudo ----------------------------------------------------------
FROM python:${PYTHON_VERSION}-bookworm@${PYTHON_DIGEST}

ARG FOAMES_DEMO_REVISION=dev
ENV DEBIAN_FRONTEND=noninteractive PIP_NO_CACHE_DIR=1 LANG=C.UTF-8 PYTHONUNBUFFERED=1 \
    SITE_NAME=demo.foames.ai FOAMES_DEMO_REVISION=${FOAMES_DEMO_REVISION} \
    GIT_PYTHON_REFRESH=quiet

# skipcq: DOK-DL3008 -- packages track the pinned base image; apt version pins are not durable across base updates
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates curl gettext-base git mariadb-client nginx redis-tools \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --only-binary :all: "frappe-bench==5.31.1" \
    && useradd --create-home --shell /bin/bash --uid 1000 frappe

COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=build --chown=frappe:frappe /home/frappe/frappe-bench /home/frappe/frappe-bench
COPY --chmod=755 deploy/demo/scripts/ /usr/local/share/foames-demo/
COPY --chmod=644 deploy/demo/nginx.conf.template /usr/local/share/foames-demo/nginx.conf.template

# Mount points for the volumes, owned by frappe so a new volume takes that ownership.
RUN mkdir -p "/home/frappe/frappe-bench/sites/${SITE_NAME}" /home/frappe/seed /home/frappe/frappe-bench/logs \
    && chown -R frappe:frappe "/home/frappe/frappe-bench/sites/${SITE_NAME}" /home/frappe/seed /home/frappe/frappe-bench/logs

USER frappe
WORKDIR /home/frappe/frappe-bench
ENV PATH="/home/frappe/frappe-bench/env/bin:${PATH}"

ENTRYPOINT ["/usr/local/share/foames-demo/entrypoint.sh"]
CMD ["web"]
