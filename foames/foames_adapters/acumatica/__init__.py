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

"""Acumatica ERP adapter.

Acumatica is an ERP with a manufacturing module, reached over its contract-based REST API
(`{instance}/entity/{Endpoint}/{Version}/{Entity}`, OAuth 2.0 resource-owner password
grant). The adapter in `adapter.py` resolves kernel references to contract entities
through Acumatica Settings' entity mappings; the whitelisted reads in `reads.py` expose
items, warehouses, work centers and production orders to users and agents.

Written from Acumatica's public Integration Development Guide; no Acumatica code or API
metadata is in the repository. Live connectivity against a real instance remains a
deployment gate (docs/vendor-interoperability.md). Setup is in
docs/vendors/acumatica/README.md.
"""

ADAPTER_KEY = "ACUMATICA"
