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

"""Emerson DeltaV Edge adapter.

DeltaV Edge is Emerson's read-only edge replica of a DeltaV system, reached over its REST API
(control hierarchy, cached parameter history, alarms, events and batch events) and, for live
streams, its MQTT/NATS publish channels. The adapter in `adapter.py` resolves references
against the graph; the whitelisted reads in `reads.py` expose the API to users and agents.
Setup is in docs/vendors/deltav_edge/README.md.
"""

ADAPTER_KEY = "DELTAV_EDGE"
