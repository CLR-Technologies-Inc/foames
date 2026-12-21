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

# Development bench for FoaMES tests.
#
# One image with Python, Node, Yarn, a MariaDB client and frappe-bench. The bench itself is created
# at first start by scripts/setup-bench.sh into the bench-data volume, so this image never has to be
# rebuilt when Frappe, ERPNext or FoaMES change. Rebuild it only to change the Python or Node version.
ARG PYTHON_VERSION=3.14
ARG NODE_VERSION=24
# Base images are pinned to reviewed manifest-list digests; override the digest ARGs together with the
# version ARGs to move a base.
ARG NODE_DIGEST=sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202
ARG PYTHON_DIGEST=sha256:e49d39abd1c4bea92dcd5ef3fc2d7af4428bddae392507ab0e9fcca47dbe50d4

FROM node:${NODE_VERSION}-bookworm-slim@${NODE_DIGEST} AS node

FROM python:${PYTHON_VERSION}-bookworm@${PYTHON_DIGEST}

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    LANG=C.UTF-8

# skipcq: DOK-DL3008 -- packages track the pinned base image; apt version pins are not durable across base updates
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        ca-certificates \
        cron \
        curl \
        default-libmysqlclient-dev \
        git \
        libffi-dev \
        mariadb-client \
        pkg-config \
        redis-tools \
        rsync \
        sudo \
    && rm -rf /var/lib/apt/lists/*

# Node and Yarn, copied from the official Node image so the version is a plain build argument.
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && npm install -g --ignore-scripts yarn@1.22.22 \
    && node --version && npm --version && yarn --version

RUN pip install --only-binary :all: --upgrade "pip==25.3" "frappe-bench==5.31.1"

# bench prefers not to run as root. The bench lives in a volume mounted at /home/frappe/benches.
RUN useradd --create-home --shell /bin/bash --uid 1000 frappe \
    && echo "frappe ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/frappe \
    && mkdir -p /home/frappe/benches /workspace \
    && chown -R frappe:frappe /home/frappe /workspace \
    # The MariaDB 11.x client wants TLS by default; the compose service offers none.
    && printf '[client]\nskip-ssl\n' > /home/frappe/.my.cnf \
    && chown frappe:frappe /home/frappe/.my.cnf

COPY --chmod=755 scripts/ /usr/local/share/foames-bench/

USER frappe
WORKDIR /home/frappe/benches

ENV PATH="/home/frappe/.local/bin:${PATH}" \
    BENCH_DIR=/home/frappe/benches/frappe-bench \
    FOAMES_SRC=/workspace/foames

CMD ["sleep", "infinity"]
