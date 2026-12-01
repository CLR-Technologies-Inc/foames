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

"""Write-up checks independent of case data and numerical reference calculations."""

import re


def noncitation_organisation_mentions(text: str, name: str, source_url: str) -> list[str]:
	"""Find whole organisation names outside lines citing the exact source URL.

	Names such as Dow must not match ordinary words such as window or downtime. A Sources
	label alone is not a citation: a line naming the organisation must cite the source URL.
	"""
	name_pattern = re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)", re.IGNORECASE)
	mentions = []
	for line in text.splitlines():
		if not name_pattern.search(line):
			continue
		urls = [url.rstrip(".,;:)]}>\"'") for url in re.findall(r"https?://[^\s<]+", line)]
		if source_url not in urls:
			mentions.append(line)
	return mentions
