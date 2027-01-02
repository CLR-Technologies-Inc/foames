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

"""One adapter per vendor API, each speaking that vendor's own tool-calling format.

| api        | Vendor API                                             | Tool format                                 |
| ---------- | ------------------------------------------------------ | ------------------------------------------- |
| openai     | OpenAI Chat Completions, and every compatible endpoint | `tools[].function`, `role: tool` results    |
| gemini     | Google Gemini API `generateContent`                    | `functionDeclarations`, `functionResponse`  |
| cohere     | Cohere Chat v2                                         | `tools[].function`, `tool_plan`             |
| watsonx    | IBM watsonx.ai `text/chat` with an IAM token           | `tools[].function`, `role: tool` results    |
| anthropic  | Anthropic Messages                                     | `tools[].input_schema`, `tool_result` blocks|
| mock       | No model: a scripted agent for tests and validation    |                                             |

Every adapter uses only the standard library and talks to the vendor's published REST API. The
loop is the same for all of them: `begin`, then `step` until a turn has no tool calls, giving each
turn's tool results back with `answer`.
"""

from __future__ import annotations

import fnmatch
import json
import re
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field

from foames_agent_stacks.http import Client, HttpError
from foames_agent_stacks.paths import fill, fill_values

DEFAULT_MAX_OUTPUT_TOKENS = 4096
BASIC_SCHEMA_DROP = {"additionalProperties", "minimum", "maximum", "$schema", "title", "default"}


class ProviderError(Exception):
	"""The vendor refused or could not answer."""


class MissingCredential(ProviderError):
	"""The stack's API key (or another setting) is not in the environment."""


@dataclass
class ToolCall:
	id: str
	name: str
	arguments: dict | None
	raw_arguments: str | None = None


@dataclass
class Turn:
	text: str = ""
	calls: list[ToolCall] = field(default_factory=list)
	input_tokens: int | None = None
	output_tokens: int | None = None
	finish: str = ""


# Keywords whose value maps names (property names, definition names) to schemas.
SCHEMA_MAPS = {"properties", "patternProperties", "$defs", "definitions", "dependentSchemas"}


def basic_schema(schema):
	"""`schema` without the keywords some tool-calling APIs reject; the toolbox still checks them.
	Names under `properties` and the like are the tool's own (a property may be called `title`)."""
	if isinstance(schema, list):
		return [basic_schema(v) for v in schema]
	if not isinstance(schema, dict):
		return schema
	out = {}
	for key, value in schema.items():
		if key in SCHEMA_MAPS and isinstance(value, dict):
			out[key] = {name: basic_schema(sub) for name, sub in value.items()}
		elif key not in BASIC_SCHEMA_DROP:
			out[key] = basic_schema(value)
	return out


def natural_key(text: str):
	return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", text)]


def pick_model(available: list[str], candidates: list[str], exclude: list[str] | None = None) -> str | None:
	"""The newest available model matching the first candidate pattern that matches any."""
	exclude = exclude or []
	for pattern in candidates:
		matches = [
			m
			for m in available
			if fnmatch.fnmatchcase(m, pattern) and not any(fnmatch.fnmatchcase(m, e) for e in exclude)
		]
		if matches:
			return max(matches, key=natural_key)
	return None


def parse_arguments(raw) -> tuple[dict | None, str | None]:
	if isinstance(raw, dict):
		return raw, None
	if raw in (None, ""):
		return {}, None
	try:
		value = json.loads(raw)
	except (TypeError, json.JSONDecodeError):
		return None, str(raw)
	return (value, None) if isinstance(value, dict) else (None, str(raw))


def zero_priced(item: dict) -> bool:
	"""True only when a model listing states a price of zero for prompts and completions (the
	OpenRouter shape: `pricing: {"prompt": "0", "completion": "0"}`). A listing without prices is not
	proof that a model is free."""
	pricing = item.get("pricing")
	if not isinstance(pricing, dict):
		return False
	try:
		return all(float(pricing.get(k)) == 0 for k in ("prompt", "completion"))
	except (TypeError, ValueError):
		return False


def result_payload(text: str):
	"""A tool result as JSON where it is JSON, for APIs that take an object."""
	try:
		return json.loads(text)
	except (TypeError, json.JSONDecodeError):
		return text


class Provider:
	api = ""
	verified = "unverified"

	def __init__(self, stack: dict, env: Mapping[str, str], client: Client | None = None):
		self.stack = stack
		self.env = env
		self.client = client or Client(timeout=float(stack.get("timeout_seconds", 180)))
		self.model = stack.get("model") or ""
		self.max_output = int(stack.get("max_output_tokens", DEFAULT_MAX_OUTPUT_TOKENS))
		self.schema_mode = stack.get("schema", "full")

	# Settings ---------------------------------------------------------------------------------

	def setting(self, name: str, default: str | None = None, required: bool = True) -> str | None:
		"""The value of the environment variable the stack names in `name`, or the stack's literal."""
		env_name = self.stack.get(name + "_env")
		if env_name:
			value = self.env.get(env_name)
			if value:
				return value
		value = self.stack.get(name, default)
		if value is None and required:
			raise MissingCredential(f"set {env_name or name} for stack {self.stack['id']}")
		return value

	def key(self) -> str:
		return self.setting("key")

	def parameters(self, spec: dict) -> dict:
		params = spec["parameters"]
		return basic_schema(params) if self.schema_mode == "basic" else params

	# Models -----------------------------------------------------------------------------------

	def list_models(self) -> list[str]:
		raise NotImplementedError

	def resolve_model(self) -> str:
		if self.model:
			return self.model
		candidates = self.stack.get("model_candidates") or []
		if not candidates:
			raise ProviderError(f"stack {self.stack['id']} names no model")
		try:
			available = self.list_models()
		except HttpError as e:
			literal = next((c for c in candidates if not any(ch in c for ch in "*?[")), None)
			if literal is None:
				raise ProviderError(f"could not list models: HTTP {e.status}") from None
			self.model = literal
			return literal
		model = pick_model(available, candidates, self.stack.get("model_exclude"))
		if model is None:
			raise ProviderError(
				f"none of {', '.join(candidates)} is offered to this key ({len(available)} models listed)"
			)
		self.model = model
		return model

	# The loop ---------------------------------------------------------------------------------

	def begin(self, system: str, prompt: str, tools: list[dict], scenario: dict | None = None) -> None:
		raise NotImplementedError

	def step(self) -> Turn:
		raise NotImplementedError

	def answer(self, turn: Turn, results: list[tuple[ToolCall, str, bool]]) -> None:
		raise NotImplementedError


# OpenAI Chat Completions and compatible endpoints -------------------------------------------------


class OpenAIChat(Provider):
	"""OpenAI, and the many endpoints that speak the same format: Azure OpenAI, NVIDIA NIM,
	OpenRouter, Mistral, Groq, Ollama, vLLM, LM Studio."""

	api = "openai"

	def base(self) -> str:
		return (self.setting("base_url", "https://api.openai.com/v1") or "").rstrip("/")

	def headers(self) -> dict:
		headers = dict(self.stack.get("headers") or {})
		if self.stack.get("key_env") or self.stack.get("key"):
			key = self.key()
			if self.stack.get("auth") == "api-key":
				headers["api-key"] = key
			else:
				headers["Authorization"] = f"Bearer {key}"
		return headers

	def list_models(self) -> list[str]:
		data = self.client.json("GET", self.base() + "/models", headers=self.headers()) or {}
		models = []
		for item in data.get("data") or []:
			supported = item.get("supported_parameters")
			if self.stack.get("require_tools") and supported is not None and "tools" not in supported:
				continue
			if self.stack.get("require_free") and not zero_priced(item):
				continue
			models.append(item.get("id"))
		return [m for m in models if m]

	def begin(self, system, prompt, tools, scenario=None):
		self.messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
		self.tools = [
			{
				"type": "function",
				"function": {
					"name": t["name"],
					"description": t["description"],
					"parameters": self.parameters(t),
				},
			}
			for t in tools
		]

	def body(self) -> dict:
		body = {"model": self.model, "messages": self.messages}
		if self.tools:
			body["tools"] = self.tools
			body["tool_choice"] = "auto"
		body[self.stack.get("max_tokens_field", "max_completion_tokens")] = self.max_output
		if "temperature" in self.stack:
			body["temperature"] = self.stack["temperature"]
		body.update(self.stack.get("extra_body") or {})
		return body

	def url(self) -> str:
		return self.base() + "/chat/completions"

	def step(self) -> Turn:
		data = self.client.json("POST", self.url(), headers=self.headers(), json_body=self.body()) or {}
		choices = data.get("choices") or []
		if not choices:
			raise ProviderError("the response has no choices")
		message = choices[0].get("message") or {}
		usage = data.get("usage") or {}
		turn = Turn(
			text=message.get("content") or "",
			input_tokens=usage.get("prompt_tokens"),
			output_tokens=usage.get("completion_tokens"),
			finish=choices[0].get("finish_reason") or "",
		)
		for call in message.get("tool_calls") or []:
			function = call.get("function") or {}
			arguments, raw = parse_arguments(function.get("arguments"))
			turn.calls.append(
				ToolCall(call.get("id") or uuid.uuid4().hex[:12], function.get("name", ""), arguments, raw)
			)
		kept = {"role": "assistant", "content": turn.text}
		if message.get("tool_calls"):
			kept["tool_calls"] = message["tool_calls"]
		self.messages.append(kept)
		return turn

	def answer(self, turn, results):
		for call, text, _is_error in results:
			self.messages.append({"role": "tool", "tool_call_id": call.id, "content": text})


# IBM watsonx.ai ----------------------------------------------------------------------------------


class Watsonx(OpenAIChat):
	"""watsonx.ai `POST /ml/v1/text/chat`: the chat format with `model_id` and a `project_id` (or
	`space_id`), authenticated with an IAM bearer token exchanged for the IBM Cloud API key."""

	api = "watsonx"
	IAM_URL = "https://iam.cloud.ibm.com/identity/token"
	_token: tuple[str, float] | None = None

	def base(self) -> str:
		region = self.setting("region", "us-south")
		return (self.setting("base_url", f"https://{region}.ml.cloud.ibm.com") or "").rstrip("/")

	def version(self) -> str:
		return self.stack.get("api_version", "2025-02-11")

	def headers(self) -> dict:
		if not self._token or self._token[1] < time.time() + 60:
			data = self.client.json(
				"POST",
				self.stack.get("iam_url", self.IAM_URL),
				form={"grant_type": "urn:ibm:params:oauth:grant-type:apikey", "apikey": self.key()},
			)
			if not data or "access_token" not in data:
				raise ProviderError("IBM Cloud IAM gave no access token")
			self._token = (data["access_token"], time.time() + float(data.get("expires_in", 3600)))
		return {"Authorization": f"Bearer {self._token[0]}"}

	def list_models(self) -> list[str]:
		url = f"{self.base()}/ml/v1/foundation_model_specs?version={self.version()}&filters=function_text_chat&limit=200"
		data = self.client.json("GET", url, headers=self.headers()) or {}
		return [r.get("model_id") for r in data.get("resources") or [] if r.get("model_id")]

	def begin(self, system, prompt, tools, scenario=None):
		super().begin(system, prompt, tools, scenario)
		self.messages[1] = {"role": "user", "content": [{"type": "text", "text": prompt}]}

	def url(self) -> str:
		return f"{self.base()}/ml/v1/text/chat?version={self.version()}"

	def body(self) -> dict:
		body = {"model_id": self.model, "messages": self.messages, "max_tokens": self.max_output}
		space = self.setting("space_id", required=False)
		if space:
			body["space_id"] = space
		else:
			body["project_id"] = self.setting("project_id")
		if self.tools:
			body["tools"] = self.tools
			body["tool_choice_option"] = "auto"
		if "temperature" in self.stack:
			body["temperature"] = self.stack["temperature"]
		return body


# Google Gemini API --------------------------------------------------------------------------------


class Gemini(Provider):
	"""`POST /v1beta/models/{model}:generateContent`. The model's content is sent back exactly as it
	came, so the thought signatures Gemini attaches to function calls travel with it; each function
	response carries the id of its call."""

	api = "gemini"

	def base(self) -> str:
		return (self.setting("base_url", "https://generativelanguage.googleapis.com/v1beta") or "").rstrip(
			"/"
		)

	def headers(self) -> dict:
		return {"x-goog-api-key": self.key()}

	def list_models(self) -> list[str]:
		models, token = [], None
		while True:
			url = self.base() + "/models?pageSize=200" + (f"&pageToken={token}" if token else "")
			data = self.client.json("GET", url, headers=self.headers()) or {}
			for item in data.get("models") or []:
				if "generateContent" in (item.get("supportedGenerationMethods") or []):
					models.append(item.get("name", "").removeprefix("models/"))
			token = data.get("nextPageToken")
			if not token:
				return [m for m in models if m]

	def begin(self, system, prompt, tools, scenario=None):
		self.system = system
		self.contents = [{"role": "user", "parts": [{"text": prompt}]}]
		field_name = "parameters" if self.schema_mode == "basic" else "parametersJsonSchema"
		self.declarations = [
			{"name": t["name"], "description": t["description"], field_name: self.parameters(t)}
			for t in tools
		]

	def step(self) -> Turn:
		body = {
			"systemInstruction": {"parts": [{"text": self.system}]},
			"contents": self.contents,
			"generationConfig": {"maxOutputTokens": self.max_output},
		}
		if self.declarations:
			body["tools"] = [{"functionDeclarations": self.declarations}]
		if "temperature" in self.stack:
			body["generationConfig"]["temperature"] = self.stack["temperature"]
		url = f"{self.base()}/models/{self.model}:generateContent"
		data = self.client.json("POST", url, headers=self.headers(), json_body=body) or {}
		candidates = data.get("candidates") or []
		usage = data.get("usageMetadata") or {}
		output = (usage.get("candidatesTokenCount") or 0) + (usage.get("thoughtsTokenCount") or 0)
		if not candidates:
			reason = (data.get("promptFeedback") or {}).get("blockReason", "no candidates")
			raise ProviderError(f"Gemini returned no candidate ({reason})")
		content = candidates[0].get("content") or {"role": "model", "parts": []}
		content.setdefault("role", "model")
		turn = Turn(
			input_tokens=usage.get("promptTokenCount"),
			output_tokens=output or None,
			finish=candidates[0].get("finishReason") or "",
		)
		texts = []
		for part in content.get("parts") or []:
			if "functionCall" in part:
				fc = part["functionCall"]
				arguments, raw = parse_arguments(fc.get("args"))
				turn.calls.append(ToolCall(fc.get("id") or "", fc.get("name", ""), arguments, raw))
			elif "text" in part and not part.get("thought"):
				texts.append(part["text"])
		turn.text = "".join(texts)
		self.contents.append(content)
		return turn

	def answer(self, turn, results):
		parts = []
		for call, text, is_error in results:
			response = {"error": text} if is_error else {"result": result_payload(text)}
			part = {"name": call.name, "response": response}
			if call.id:
				part["id"] = call.id
			parts.append({"functionResponse": part})
		self.contents.append({"role": "user", "parts": parts})


# Cohere Chat v2 -----------------------------------------------------------------------------------


class Cohere(Provider):
	"""`POST /v2/chat`. The assistant turn goes back with its `tool_plan` and `tool_calls`."""

	api = "cohere"

	def base(self) -> str:
		return (self.setting("base_url", "https://api.cohere.com") or "").rstrip("/")

	def headers(self) -> dict:
		return {"Authorization": f"Bearer {self.key()}"}

	def list_models(self) -> list[str]:
		data = self.client.json(
			"GET", self.base() + "/v1/models?endpoint=chat&page_size=1000", headers=self.headers()
		)
		return [m.get("name") for m in (data or {}).get("models") or [] if m.get("name")]

	def begin(self, system, prompt, tools, scenario=None):
		self.messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
		self.tools = [
			{
				"type": "function",
				"function": {
					"name": t["name"],
					"description": t["description"],
					"parameters": self.parameters(t),
				},
			}
			for t in tools
		]

	def step(self) -> Turn:
		body = {"model": self.model, "messages": self.messages, "max_tokens": self.max_output}
		if self.tools:
			body["tools"] = self.tools
		if "temperature" in self.stack:
			body["temperature"] = self.stack["temperature"]
		data = (
			self.client.json("POST", self.base() + "/v2/chat", headers=self.headers(), json_body=body) or {}
		)
		message = data.get("message") or {}
		tokens = (
			(data.get("usage") or {}).get("tokens") or (data.get("usage") or {}).get("billed_units") or {}
		)
		text = "".join(c.get("text", "") for c in message.get("content") or [] if c.get("type") == "text")
		turn = Turn(
			text=text,
			input_tokens=tokens.get("input_tokens"),
			output_tokens=tokens.get("output_tokens"),
			finish=data.get("finish_reason") or "",
		)
		for call in message.get("tool_calls") or []:
			function = call.get("function") or {}
			arguments, raw = parse_arguments(function.get("arguments"))
			turn.calls.append(
				ToolCall(call.get("id") or uuid.uuid4().hex[:12], function.get("name", ""), arguments, raw)
			)
		kept: dict = {"role": "assistant"}
		if message.get("tool_calls"):
			kept["tool_calls"] = message["tool_calls"]
			if message.get("tool_plan"):
				kept["tool_plan"] = message["tool_plan"]
		else:
			kept["content"] = text
		self.messages.append(kept)
		return turn

	def answer(self, turn, results):
		for call, text, _is_error in results:
			self.messages.append({"role": "tool", "tool_call_id": call.id, "content": text})


# Anthropic Messages -------------------------------------------------------------------------------


class Anthropic(Provider):
	"""`POST /v1/messages`. The assistant content goes back as it came; results are `tool_result`
	blocks in one user turn."""

	api = "anthropic"

	def base(self) -> str:
		return (self.setting("base_url", "https://api.anthropic.com") or "").rstrip("/")

	def headers(self) -> dict:
		return {"x-api-key": self.key(), "anthropic-version": self.stack.get("api_version", "2023-06-01")}

	def list_models(self) -> list[str]:
		data = self.client.json("GET", self.base() + "/v1/models?limit=1000", headers=self.headers()) or {}
		return [m.get("id") for m in data.get("data") or [] if m.get("id")]

	def begin(self, system, prompt, tools, scenario=None):
		self.system = system
		self.messages = [{"role": "user", "content": prompt}]
		self.tools = [
			{"name": t["name"], "description": t["description"], "input_schema": self.parameters(t)}
			for t in tools
		]

	def step(self) -> Turn:
		body = {
			"model": self.model,
			"max_tokens": self.max_output,
			"system": self.system,
			"messages": self.messages,
		}
		if self.tools:
			body["tools"] = self.tools
		if "temperature" in self.stack:
			body["temperature"] = self.stack["temperature"]
		data = (
			self.client.json("POST", self.base() + "/v1/messages", headers=self.headers(), json_body=body)
			or {}
		)
		content = data.get("content") or []
		usage = data.get("usage") or {}
		turn = Turn(
			text="".join(b.get("text", "") for b in content if b.get("type") == "text"),
			input_tokens=usage.get("input_tokens"),
			output_tokens=usage.get("output_tokens"),
			finish=data.get("stop_reason") or "",
		)
		for block in content:
			if block.get("type") == "tool_use":
				arguments, raw = parse_arguments(block.get("input"))
				turn.calls.append(ToolCall(block.get("id", ""), block.get("name", ""), arguments, raw))
		self.messages.append({"role": "assistant", "content": content})
		return turn

	def answer(self, turn, results):
		self.messages.append(
			{
				"role": "user",
				"content": [
					{"type": "tool_result", "tool_use_id": call.id, "content": text, "is_error": is_error}
					for call, text, is_error in results
				],
			}
		)


# Scripted agent -----------------------------------------------------------------------------------


class Mock(Provider):
	"""No model. `script: reference` follows the scenario's `mock.reference` steps and fills its
	answer template from the tool results it received; `script: noop` answers without looking.
	Used to check that each scenario can be passed and that doing nothing fails it."""

	api = "mock"
	verified = "verified"

	def resolve_model(self) -> str:
		self.model = "mock-" + self.stack.get("script", "noop")
		return self.model

	def begin(self, system, prompt, tools, scenario=None):
		script = ((scenario or {}).get("mock") or {}).get(self.stack.get("script", "noop")) or {}
		self.steps = list(script.get("steps") or [])
		self.final = script.get("answer", "I could not find that information.")
		self.seen: dict = {}

	def step(self) -> Turn:
		if self.steps:
			step = self.steps.pop(0)
			return Turn(
				calls=[
					ToolCall(f"mock-{i}", c["tool"], fill_values(c.get("arguments", {}), self.seen))
					for i, c in enumerate(step)
				],
				finish="tool_calls",
			)
		return Turn(text=fill(self.final, self.seen), finish="stop")

	def answer(self, turn, results):
		for call, text, _is_error in results:
			self.seen[call.name] = result_payload(text)


PROVIDERS = {cls.api: cls for cls in (OpenAIChat, Watsonx, Gemini, Cohere, Anthropic, Mock)}


def make_provider(stack: dict, env: Mapping[str, str], client: Client | None = None) -> Provider:
	try:
		cls = PROVIDERS[stack["api"]]
	except KeyError:
		raise ProviderError(f"stack {stack.get('id')} names unknown api {stack.get('api')!r}") from None
	return cls(stack, env, client)
