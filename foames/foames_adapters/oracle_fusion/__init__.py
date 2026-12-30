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

"""Oracle Fusion adapter.

Oracle Fusion Cloud Applications (including Fusion Cloud SCM and Manufacturing) are
reached over the pod's `/fscmRestApi/resources/{version}/{resource}` REST API. The
adapter in `adapter.py` resolves kernel references to Fusion resources through Oracle
Fusion Settings' entity mappings; the whitelisted reads in `reads.py` expose items,
work orders and work order operations to users and agents.

Written independently from Oracle's public REST reference shape and the endpoint
structure in Oracle's own UPL-licensed `fusion-scm-nodes` samples; no Oracle code or
API metadata is in the repository. Live connectivity against a real pod remains a
deployment gate (docs/vendor-interoperability.md). Setup is in
docs/vendors/oracle_fusion/README.md.
"""

ADAPTER_KEY = "ORACLE_FUSION"
