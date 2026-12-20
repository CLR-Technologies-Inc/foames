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

# OpenFOAM worker image for the foames-openfoam runner.
#
# SCAFFOLD: the base image tag must be verified against OpenFOAM's published
# v2606 packages before use (see docs/vendors/openfoam/README.md). OpenFOAM is
# GPL; its binaries live ONLY in this worker image and are never bundled into
# the Apache-2.0 FoaMES package. The runner talks to the solver through its
# command-line tools as a separate process — no linking, no source inclusion.
#
# Build:  docker build -t foames-openfoam-worker:2606 bridges/openfoam/worker
# Run:    docker run --rm -v /var/lib/foames-openfoam:/work -p 127.0.0.1:8765:8765 \
#           -e FOAMES_OPENFOAM_TOKEN=... foames-openfoam-worker:2606 serve

ARG OPENFOAM_IMAGE=openfoam/openfoam2606:2606
FROM ${OPENFOAM_IMAGE}

# The runner itself is standard-library Python; install it without dependencies. It is built from
# this repository's own source, so its build step runs our setup, not a downloaded one.
COPY bridges/openfoam /opt/foames-openfoam
RUN python3 -m pip install --no-cache-dir --no-deps /opt/foames-openfoam  # NOSONAR

# Non-root execution: the solver never needs root.
RUN useradd --create-home --uid 10001 foames && chown -R foames /work 2>/dev/null || true
USER foames

ENV FOAM_TUTORIALS=/opt/openfoam*/tutorials
WORKDIR /work
EXPOSE 8765

ENTRYPOINT ["python3", "-m", "foames_openfoam"]
# The all-interface bind is inside the container. Publish it only to host loopback and terminate
# TLS in a reverse proxy as documented in docs/vendors/openfoam/README.md.
CMD ["serve", "--host", "0.0.0.0", "--port", "8765"]
