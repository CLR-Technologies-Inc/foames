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

"""Isolated OpenFOAM CFD runner and provider for FoaMES."""

from foames_openfoam.cases import BUILTIN_CASES, CaseSpec, case_names, get_case
from foames_openfoam.lifecycle import RUN_STATES, Run, RunStore, idempotency_key, transition
from foames_openfoam.manifest import ManifestError, config_hash, validate_manifest
from foames_openfoam.runner import Cancelled, RunnerError, request_cancel, residual_summary, run_case
from foames_openfoam.service import Provider, serve

__version__ = "0.1.0"

__all__ = [
	"BUILTIN_CASES",
	"RUN_STATES",
	"Cancelled",
	"CaseSpec",
	"ManifestError",
	"Provider",
	"Run",
	"RunStore",
	"RunnerError",
	"case_names",
	"config_hash",
	"get_case",
	"idempotency_key",
	"request_cancel",
	"residual_summary",
	"run_case",
	"serve",
	"transition",
	"validate_manifest",
]
