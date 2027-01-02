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

"""The tools one run may use, and the guard every call passes before it reaches the site.

Every stack gets the same tool list from the site's own MCP catalogue. Read tools run. A write tool
is offered only when the scenario allows it, and by default it is held: the call and its arguments
are recorded for the report and the site is not touched (`writes="dry-run"`). `writes="forward"`
sends allowed writes to the site, where the FoaMES read-only gate still applies. Arguments are
checked against the tool's input schema first, so a malformed call is answered with a tool error
the model can correct, the same way the site would answer it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from foames_agent_stacks.site import Site

RESULT_LIMIT = 20000
WRITE_POLICIES = ("dry-run", "forward", "refuse")

TYPES = {
	"string": (str,),
	"integer": (int,),
	"number": (int, float),
	"boolean": (bool,),
	"array": (list,),
	"object": (dict,),
	"null": (type(None),),
}


def is_write(tool: dict) -> bool:
	"""MCP's default for readOnlyHint is false, so a tool without the hint counts as a write."""
	return not (tool.get("annotations") or {}).get("readOnlyHint", False)


def schema_problems(schema: dict, arguments) -> list[str]:
	"""Shallow JSON Schema check: object shape, required keys, unknown keys, top-level types, enums."""
	if not isinstance(arguments, dict):
		return ["arguments must be a JSON object"]
	problems = []
	properties = schema.get("properties") or {}
	for key in schema.get("required") or []:
		if key not in arguments:
			problems.append(f"missing required argument {key!r}")
	for key, value in arguments.items():
		spec = properties.get(key)
		if spec is None:
			if schema.get("additionalProperties") is False:
				problems.append(f"unknown argument {key!r}")
			continue
		expected = spec.get("type")
		allowed = TYPES.get(expected) if isinstance(expected, str) else None
		if allowed and (
			not isinstance(value, allowed) or (expected != "boolean" and isinstance(value, bool))
		):
			problems.append(f"argument {key!r} must be {expected}")
		elif "enum" in spec and value not in spec["enum"]:
			problems.append(f"argument {key!r} must be one of {', '.join(str(v) for v in spec['enum'])}")
	return problems


def result_text(result: dict) -> str:
	parts = [c.get("text", "") for c in result.get("content") or [] if c.get("type") == "text"]
	return "\n".join(parts)


@dataclass
class Call:
	"""One tool call as the report shows it."""

	name: str
	arguments: dict
	text: str
	is_error: bool
	write: bool = False
	sent: bool = True
	structured: object = None

	def as_dict(self) -> dict:
		return {
			"name": self.name,
			"arguments": self.arguments,
			"result": self.text,
			"is_error": self.is_error,
			"write": self.write,
			"sent": self.sent,
		}


@dataclass
class Toolbox:
	site: Site
	tools: list[dict]
	allowed_writes: tuple[str, ...] = ()
	writes: str = "dry-run"
	only: tuple[str, ...] = ()
	calls: list[Call] = field(default_factory=list)

	def __post_init__(self):
		if self.writes not in WRITE_POLICIES:
			raise ValueError(f"writes must be one of {', '.join(WRITE_POLICIES)}")
		offered = []
		for tool in self.tools:
			if self.only and tool["name"] not in self.only:
				continue
			if is_write(tool) and (tool["name"] not in self.allowed_writes or self.writes == "refuse"):
				continue
			offered.append(tool)
		self.offered = {tool["name"]: tool for tool in offered}

	def specs(self) -> list[dict]:
		"""name, description and JSON Schema of each offered tool, for the providers to translate."""
		return [
			{
				"name": tool["name"],
				"description": tool.get("description") or tool.get("title") or tool["name"],
				"parameters": tool.get("inputSchema") or {"type": "object", "properties": {}},
			}
			for tool in self.offered.values()
		]

	def call(self, name: str, arguments) -> Call:
		tool = self.offered.get(name)
		if tool is None:
			call = Call(
				name,
				arguments if isinstance(arguments, dict) else {},
				f"Unknown tool {name!r}.",
				True,
				sent=False,
			)
		elif problems := schema_problems(tool.get("inputSchema") or {}, arguments):
			call = Call(
				name, arguments if isinstance(arguments, dict) else {}, "; ".join(problems), True, sent=False
			)
		elif is_write(tool) and self.writes == "dry-run":
			text = json.dumps(
				{
					"dry_run": True,
					"message": "Recorded for review in this comparison; the site was not changed.",
				}
			)
			call = Call(name, arguments, text, False, write=True, sent=False)
		else:
			result = self.site.call_tool(name, arguments, idempotent=not is_write(tool))
			text = result_text(result)
			if len(text) > RESULT_LIMIT:
				text = text[:RESULT_LIMIT] + f"\n[cut at {RESULT_LIMIT} characters; ask for fewer rows]"
			call = Call(
				name,
				arguments,
				text,
				bool(result.get("isError")),
				write=is_write(tool),
				structured=result.get("structuredContent"),
			)
		self.calls.append(call)
		return call
