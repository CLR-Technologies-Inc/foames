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

# The visitor-run comparison service (python -m foames_agent_stacks serve). Standard library only.
FROM python:3.13-alpine

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN adduser -D -H -u 10001 stacks && install -d -o stacks -g stacks /var/lib/agent-stacks
WORKDIR /opt/agent-stacks
COPY foames_agent_stacks ./foames_agent_stacks
COPY scenarios ./scenarios
COPY recorded ./recorded
COPY stacks.json free.json ./
USER stacks
EXPOSE 8090
HEALTHCHECK --interval=30s --timeout=5s \
	CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8090/healthz', timeout=3)"
ENTRYPOINT ["python", "-m", "foames_agent_stacks", "serve", "--host", "0.0.0.0", "--port", "8090", "--state", "/var/lib/agent-stacks"]
