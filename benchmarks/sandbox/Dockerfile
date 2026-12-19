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

# The container the benchmark runs agents in: it sees only the task workspace, mounted at
# /workspace, never the hidden tests or the reference solutions.
#
#   docker build -t foames-bench-agent benchmarks/sandbox
#   docker build --build-arg NPM_AGENT_PACKAGE_JSON=my-agents.json \
#     --build-arg NPM_AGENT_PACKAGE_LOCK=my-agents-lock.json \
#     -t foames-bench-agent benchmarks/sandbox
#
# The base is pinned to a reviewed manifest digest of python:3.12-slim; there is no tag-only
# fallback. Override PYTHON_DIGEST with another reviewed digest to move the base. npm agents come
# only from a lockfile committed in the build context; the bundled lock installs Codex CLI.
ARG PYTHON_DIGEST=sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14
FROM python:3.12-slim@${PYTHON_DIGEST}

ARG NPM_AGENTS=""
ARG NPM_AGENT_PACKAGE_JSON="npm-agents.json"
ARG NPM_AGENT_PACKAGE_LOCK="npm-agents-lock.json"
ARG PIP_AGENTS=""
ARG PIP_AGENT_REQUIREMENTS="requirements-agents.txt"

# skipcq: DOK-DL3008 -- packages track the pinned base image; apt version pins are not durable across base updates
RUN apt-get update \
	&& apt-get install -y --no-install-recommends git ca-certificates curl nodejs npm \
	&& rm -rf /var/lib/apt/lists/*
COPY install-npm-agents.sh validate-npm-lock.py /tmp/
COPY ${NPM_AGENT_PACKAGE_JSON} /opt/npm-agents/package.json
COPY ${NPM_AGENT_PACKAGE_LOCK} /opt/npm-agents/package-lock.json
COPY ${PIP_AGENT_REQUIREMENTS} /tmp/requirements-agents.txt
RUN if [ -n "$PIP_AGENTS" ]; then echo "PIP_AGENTS is retired; use a fully pinned, hashed PIP_AGENT_REQUIREMENTS lockfile" >&2; exit 1; fi \
	&& if [ -n "$NPM_AGENTS" ]; then echo "NPM_AGENTS is retired; use NPM_AGENT_PACKAGE_JSON and NPM_AGENT_PACKAGE_LOCK" >&2; exit 1; fi \
	&& pip install --only-binary :all: --require-hashes --no-cache-dir -r /tmp/requirements-agents.txt

# The harness runs the container as your user with HOME=/tmp, so agents can write their config.
RUN git config --system user.name "foames-bench agent" \
	&& git config --system user.email "agent@localhost" \
	&& git config --system --add safe.directory /workspace
ENV PYTHONDONTWRITEBYTECODE=1
# Never run agents as root. On Linux and macOS the harness passes --user with your uid:gid,
# which overrides this; where it cannot (Windows hosts), the agent runs as this unprivileged
# user with the same HOME=/tmp layout.
RUN useradd --uid 10001 --user-group --no-create-home --home-dir /tmp --shell /usr/sbin/nologin agent \
	&& mkdir -p /workspace /opt/npm-agents \
	&& chown -R agent:agent /workspace /opt/npm-agents
ENV HOME=/tmp
ENV PATH="/opt/npm-agents/node_modules/.bin:${PATH}"
USER agent
RUN sh /tmp/install-npm-agents.sh /opt/npm-agents
WORKDIR /workspace
