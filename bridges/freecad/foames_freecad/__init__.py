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

"""Read-only FreeCAD document inspection bridge for FoaMES.

FreeCAD is a desktop CAD application, not a service: this package never imports
FreeCAD. It prepares a versioned request, runs `freecad_probe.py` inside a
separate FreeCAD Python runtime the operator configures, and normalises the
result into a stable JSON manifest. Standard library only.
"""

from foames_freecad.manifest import MANIFEST_VERSION, ManifestError, build_manifest, validate_manifest
from foames_freecad.protocol import (
	PROTOCOL_VERSION,
	BridgeError,
	Request,
	Response,
	decode_request,
	decode_response,
	encode,
)

__version__ = "0.1.0"

__all__ = [
	"MANIFEST_VERSION",
	"PROTOCOL_VERSION",
	"BridgeError",
	"ManifestError",
	"Request",
	"Response",
	"build_manifest",
	"decode_request",
	"decode_response",
	"encode",
	"validate_manifest",
]
