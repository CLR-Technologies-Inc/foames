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

"""Onshape CAD/PDM connector.

Onshape is a CAD and data-management source, not an ERP: this package does not
implement `foames.foames_adapters.base.ERPAdapter` and is not registered in the
`foames_erp_adapters` hook. It reads document, part-studio, part, assembly and
drawing metadata over Onshape's REST API and records revision-aware CAD
references in the `Onshape CAD Reference` DocType. Setup is in
docs/vendors/onshape/README.md.

Modules that import nothing from Frappe: `auth.py` (request signatures),
`model.py` (CAD reference values, URLs and pinned/unreleased state), `client.py`
(the REST client and its error classes) and `fake.py` (the scripted stand-in the
tests use). The Frappe side is `api.py` and the two DocTypes under
`foames/foames_adapters/doctype/onshape_*`.
"""
