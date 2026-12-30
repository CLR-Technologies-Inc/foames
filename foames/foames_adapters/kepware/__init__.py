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

"""Kepware (PTC / Velotic) adapter.

Kepware is a connectivity platform, not an ERP: it does not resolve kernel
references, so nothing here registers under `foames_erp_adapters`. What it provides
is a read-only client for the Kepware Configuration API (`client.py`, pure) and the
whitelisted reads in `reads.py` that list a server's channels, devices, tag groups
and tags — the inventory a site needs to map Kepware tags onto FoaMES machines and
node maps, the same role Ignition's tag tree plays. Live data still flows through
the existing gateways (Sparkplug B over MQTT, OPC UA, signed webhook); see
docs/vendors/kepware/README.md.

Written independently from PTC's public Configuration API documentation; the MIT
`kepconfig` SDK exists for the same API but is not a dependency. Live connectivity
against a real server remains a deployment gate (docs/vendor-interoperability.md).
"""
