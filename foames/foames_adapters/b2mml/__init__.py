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


"""ISA-95 Part 2 objects in FoaMES, and B2MML import and export.

`isa95` holds a neutral ISA-95 object model and the table that maps each object to a FoaMES DocType.
`b2mml` reads and writes that model as B2MML XML. Both are plain Python. `api` binds them to a site.
"""
