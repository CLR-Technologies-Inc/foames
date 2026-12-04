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

"""Post events to the FoaMES machine-event webhook, signed. Standard library only.

The signature is the one in foames.foames_mes.signing: hex HMAC-SHA256 of `<timestamp>.<body>`
with the webhook secret from Machine Data Settings, sent in `X-FoaMES-Signature`, with the Unix
timestamp in `X-FoaMES-Timestamp`. Events carry ids derived from the agent instance, the device and the MTConnect sequence
number, so a retry after an unclear answer or a replayed window cannot store a reading twice; FoaMES
reports the repeat as a rejected duplicate. (Started from the historian bridge's sender; each bridge
is a standalone package, so it is copied rather than shared. This one also refuses plain HTTP to
anything but this computer, follows no redirects, and checks the shape of each answer.)
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

INGEST_PATH = "/api/method/foames.foames_mes.api.ingest_machine_events"
SIGNATURE_HEADER = "X-FoaMES-Signature"
TIMESTAMP_HEADER = "X-FoaMES-Timestamp"

log = logging.getLogger("foames_mtconnect")


class SendError(RuntimeError):
	pass


def sign(secret: str, timestamp: int | str, body: bytes) -> str:
	return hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


def check_site(site: str) -> str:
	"""The site URL, if it is HTTPS, or HTTP to this computer. Anything else would send the
	webhook signature or the API token where the network could read it."""
	site = (site or "").strip().rstrip("/")
	parts = urlsplit(site)
	if parts.scheme == "https" and parts.hostname:
		return site
	if parts.scheme == "http" and _is_local(parts.hostname):
		return site
	raise SendError(
		f"the FoaMES site must be an https:// address (http:// only to this computer), not {site!r}"
	)


def _is_local(host: str | None) -> bool:
	if host == "localhost":
		return True
	try:
		return ipaddress.ip_address(host or "").is_loopback
	except ValueError:
		return False


def ingest_url(site: str) -> str:
	"""The webhook URL for a site URL (or the full webhook URL, unchanged)."""
	site = check_site(site)
	return site if site.endswith(INGEST_PATH) else site + INGEST_PATH


class _NoRedirect(urllib.request.HTTPRedirectHandler):
	"""Follow no redirect: a POST carrying a signature or a token goes only where it was sent."""

	def redirect_request(self, req, fp, code, msg, headers, newurl):
		raise urllib.error.HTTPError(
			req.full_url, code, f"redirected to {newurl}; give the final address instead", headers, fp
		)


_OPENER = urllib.request.build_opener(_NoRedirect)
# http:// is allowed only to this computer, so that request must not go through a proxy either.
_LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def _default_open(url: str):
	return (_LOCAL_OPENER if urlsplit(url).scheme == "http" else _OPENER).open


def _answer(response, url: str) -> dict:
	"""The `message` of a Frappe JSON answer, which must be an object."""
	raw = response.read()
	try:
		payload = json.loads(raw)
	except ValueError:
		raise SendError(f"FoaMES at {url} did not answer with JSON: {raw[:200]!r}") from None
	message = payload.get("message", payload) if isinstance(payload, dict) else None
	if not isinstance(message, dict):
		raise SendError(f"FoaMES at {url} gave an answer of an unexpected shape: {raw[:200]!r}")
	return message


class WebhookSender:
	"""send(events) posts them in batches and returns the combined {"accepted", "rejected"}.

	A rejected duplicate is normal after a retry or a replay. Network errors and 5xx answers are
	retried with exponential backoff; a 4xx answer (bad signature, bad body) raises at once."""

	def __init__(
		self,
		site: str,
		secret: str,
		*,
		batch_size: int = 200,
		timeout: float = 30,
		retries: int = 4,
		backoff: float = 1.0,
		opener=None,
		clock=time.time,
		sleep=time.sleep,
	):
		if not secret:
			raise SendError("the FoaMES webhook secret is empty")
		self.url = ingest_url(site)
		self.secret = secret
		self.batch_size = max(int(batch_size), 1)
		self.timeout = timeout
		self.retries = max(int(retries), 0)
		self.backoff = backoff
		self._open = opener or _default_open(self.url)
		self._clock = clock
		self._sleep = sleep

	def send(self, events: list[dict]) -> dict:
		result: dict[str, list] = {"accepted": [], "rejected": []}
		for start in range(0, len(events), self.batch_size):
			answer = self._post(events[start : start + self.batch_size])
			result["accepted"].extend(answer.get("accepted") or [])
			result["rejected"].extend(answer.get("rejected") or [])
		return result

	def _post(self, batch: list[dict]) -> dict:
		body = json.dumps({"events": batch}, separators=(",", ":"), default=str, allow_nan=False).encode()
		attempt = 0
		while True:
			timestamp = str(int(self._clock()))
			request = urllib.request.Request(
				self.url,
				data=body,
				method="POST",
				headers={
					"Content-Type": "application/json",
					TIMESTAMP_HEADER: timestamp,
					SIGNATURE_HEADER: sign(self.secret, timestamp, body),
				},
			)
			try:
				with self._open(request, timeout=self.timeout) as response:
					answer = _answer(response, self.url)
				_check_disposition(answer, len(batch), self.url)
				return answer
			except urllib.error.HTTPError as e:
				if e.code < 500 or attempt >= self.retries:
					raise SendError(f"FoaMES answered {e.code}: {_reason(e)}") from e
			except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
				if attempt >= self.retries:
					raise SendError(f"cannot reach FoaMES at {self.url}: {e}") from e
			delay = self.backoff * (2**attempt)
			log.warning("posting to FoaMES failed, retrying in %.1f s", delay)
			self._sleep(delay)
			attempt += 1


def _check_disposition(answer: dict, posted: int, url: str) -> None:
	"""FoaMES puts every posted event in `accepted` or in `rejected` (as {"event", "reason"})."""
	accepted, rejected = answer.get("accepted"), answer.get("rejected")
	if not isinstance(accepted, list) or not isinstance(rejected, list):
		raise SendError(f"FoaMES at {url} answered without accepted and rejected lists: {answer}")
	if not all(
		isinstance(r, dict) and "reason" in r and isinstance(r.get("event", {}), dict) for r in rejected
	):
		raise SendError(f"FoaMES at {url} answered with a malformed rejection: {rejected}")
	if len(accepted) + len(rejected) != posted:
		raise SendError(
			f"FoaMES at {url} accounted for {len(accepted) + len(rejected)} of {posted} events posted"
		)


def _reason(error) -> str:
	if 300 <= getattr(error, "code", 0) < 400:
		return str(error.msg)
	try:
		return error.read().decode("utf-8", errors="replace")[:500]
	except Exception:
		return str(error)


TOPOLOGY_PATH = "/api/method/foames.foames_topology.api.ingest"


def post_topology(report: dict, site: str, api_key: str, api_secret: str, *, timeout=30, opener=None) -> dict:
	"""Post a collector report to FoaMES's topology ingest, as a user with the FoaMES Integration
	role (`Authorization: token <key>:<secret>`). A 4xx or 5xx answer raises SendError."""
	if not (api_key and api_secret):
		raise SendError("the topology report needs FOAMES_API_KEY and FOAMES_API_SECRET")
	site = check_site(site)
	url = site if site.endswith(TOPOLOGY_PATH) else site + TOPOLOGY_PATH
	request = urllib.request.Request(
		url,
		data=json.dumps({"report": report}, default=str).encode(),
		method="POST",
		headers={
			"Content-Type": "application/json",
			"Accept": "application/json",
			"Authorization": f"token {api_key}:{api_secret}",
		},
	)
	try:
		with (opener or _default_open(url))(request, timeout=timeout) as response:
			answer = _answer(response, url)
	except urllib.error.HTTPError as e:
		raise SendError(f"FoaMES answered {e.code}: {_reason(e)}") from e
	except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
		raise SendError(f"cannot reach FoaMES at {url}: {e}") from e
	rejected = answer.get("rejected")
	if not isinstance(rejected, list) or not all(isinstance(r, dict) for r in rejected):
		raise SendError(f"FoaMES at {url} answered without a list of rejected items: {answer}")
	return answer
