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

"""Read-only bridge from the Open Industry Project simulator (https://github.com/Open-Industry-Project/
Open-Industry-Project, MIT) to FoaMES machine events and topology. It contains none of the
simulator's code and only uses the interfaces it publishes: its OPC UA server and MQTT publisher."""

from foames_open_industry.config import Config, from_dict, load
from foames_open_industry.mapping import Mapper, MappingError, Snapshot, TagMapping, load_tag_map
from foames_open_industry.sender import SendError, WebhookSender, ingest_url, post_topology, sign
from foames_open_industry.sources import (
	MqttSource,
	OpcUaSource,
	ReplaySource,
	SourceError,
	capture_line,
	node_id,
	parse_payload,
	tag_of_topic,
)

__version__ = "0.1.0"

# The simulator commit this bridge was written and checked against. The project has no releases yet
# and says any update may break things, so pin this commit when you build the simulator.
UPSTREAM_COMMIT = "69f40e81fa2327f6e209cb395a0c84cacce7e199"

__all__ = [
	"UPSTREAM_COMMIT",
	"Config",
	"Mapper",
	"MappingError",
	"MqttSource",
	"OpcUaSource",
	"ReplaySource",
	"SendError",
	"Snapshot",
	"SourceError",
	"TagMapping",
	"WebhookSender",
	"capture_line",
	"from_dict",
	"ingest_url",
	"load",
	"load_tag_map",
	"node_id",
	"parse_payload",
	"post_topology",
	"sign",
	"tag_of_topic",
]
