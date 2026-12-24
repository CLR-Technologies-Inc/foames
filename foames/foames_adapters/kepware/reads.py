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

"""Read a Kepware server's project configuration through its Configuration API.

These methods only read — the API also accepts project changes, but those are a
separate gated decision. They use the site's Kepware Settings: base URL (the HTTPS
port is part of it), authentication (Basic or bearer token) and CA bundle. The
answers are the tag/device/channel inventory a site maps onto FoaMES machines and
node maps; the data itself still arrives through the gateways.
"""

from __future__ import annotations

import frappe
from frappe import _

from foames.foames_adapters.kepware.client import KepwareError, name_of

DOCTYPE = "Kepware Settings"
MAX_LIMIT = 5000


def _settings():
	frappe.has_permission(DOCTYPE, "read", throw=True)
	doc = frappe.get_cached_doc(DOCTYPE)
	if not doc.enabled or not (doc.base_url or "").strip():
		frappe.throw(_("Enable Kepware Settings and set its base URL first"))
	return doc


def _client():
	return _settings().client()


def _call(fn, *args, **kwargs):
	try:
		return fn(*args, **kwargs)
	except KepwareError as e:
		frappe.throw(_("Kepware answered: {0}").format(str(e)))


def _limit(limit: int | None) -> int:
	"""Clamp a caller's limit into [1, MAX_LIMIT]; None means the cap itself."""
	if limit is None:
		return MAX_LIMIT
	try:
		value = int(limit)
	except (TypeError, ValueError):
		frappe.throw(_("Limit must be a whole number"))
	return max(1, min(value, MAX_LIMIT))


def _page(rows: list, limit: int | None) -> list:
	return rows[: _limit(limit)]


def _brief(row: dict) -> dict:
	"""The few fields a caller needs to recognise an object, without the full
	property set (which differs per driver)."""
	return {
		"name": name_of(row),
		"description": row.get("common.ALLTYPES_DESCRIPTION") or "",
		"driver": row.get("servermain.MULTIPLE_TYPES_CHANNEL_DRIVER")
		or row.get("servermain.MULTIPLE_TYPES_DEVICE_DRIVER")
		or "",
		"address": row.get("servermain.TAG_ADDRESS") or "",
		"data_type": row.get("servermain.TAG_DATA_TYPE") or "",
	}


@frappe.whitelist()
def list_channels(limit: int | None = None) -> list:
	"""The Kepware project's channels (one per device driver connection)."""
	rows = _call(_client().channels)
	return _page([_brief(row) for row in rows], limit)


@frappe.whitelist()
def list_devices(channel_name: str, limit: int | None = None) -> list:
	"""The devices under one channel."""
	rows = _call(_client().devices, channel_name)
	return _page([_brief(row) for row in rows], limit)


@frappe.whitelist()
def list_tag_groups(channel_name: str, device_name: str, limit: int | None = None) -> list:
	"""The tag groups under one device."""
	rows = _call(_client().tag_groups, channel_name, device_name)
	return _page([_brief(row) for row in rows], limit)


@frappe.whitelist()
def list_tags(
	channel_name: str, device_name: str, tag_group: str | None = None, limit: int | None = None
) -> list:
	"""The tags directly on a device, or inside one of its tag groups when
	`tag_group` is given. Kepware nests tags under groups, so walk both."""
	client = _client()
	if (tag_group or "").strip():
		rows = _call(client.group_tags, channel_name, device_name, tag_group.strip())
	else:
		rows = _call(client.tags, channel_name, device_name)
	return _page([_brief(row) for row in rows], limit)


@frappe.whitelist()
def get_tag(channel_name: str, device_name: str, tag_name: str) -> dict | None:
	"""One tag's full property set (address, data type, scan rate, access)."""
	row = _call(_client().tag, channel_name, device_name, tag_name)
	return row if isinstance(row, dict) else None


def mcp_tools():
	"""The Kepware read tools for the MCP server (registered with `foames_mcp_tools`)."""
	from foames.foames_mcp.protocol import Tool

	base = "foames.foames_adapters.kepware.reads"

	def s(description):
		return {"type": "string", "description": description}

	def i(description, **extra):
		return {"type": "integer", "description": description, **extra}

	def schema(properties, required=None):
		out = {"type": "object", "properties": properties, "additionalProperties": False}
		if required:
			out["required"] = required
		return out

	limit = i("Maximum records to return", minimum=1, maximum=MAX_LIMIT)
	return [
		Tool(
			name="foames_kepware_list_channels",
			title="List Kepware channels",
			description="The channels of the configured Kepware server's project. Reads only.",
			method=f"{base}.list_channels",
			input_schema=schema({"limit": limit}),
		),
		Tool(
			name="foames_kepware_list_devices",
			title="List Kepware devices",
			description="The devices under one Kepware channel. Reads only.",
			method=f"{base}.list_devices",
			input_schema=schema(
				{"channel_name": s("Kepware channel name"), "limit": limit}, ["channel_name"]
			),
		),
		Tool(
			name="foames_kepware_list_tags",
			title="List Kepware tags",
			description="The tags on a Kepware device, or inside one tag group. Reads only.",
			method=f"{base}.list_tags",
			input_schema=schema(
				{
					"channel_name": s("Kepware channel name"),
					"device_name": s("Kepware device name"),
					"tag_group": s("Tag group name, when the tags live in a group"),
					"limit": limit,
				},
				["channel_name", "device_name"],
			),
		),
	]
