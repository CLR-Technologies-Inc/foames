# AGENTS.md: the Kepware adapter

Read this when you work in `foames/foames_adapters/kepware/` or on the Kepware Settings DocType under `foames/foames_adapters/doctype/`. The rules that hold for every adapter are in [../AGENTS.md](../AGENTS.md), the project-wide rules are in the root [AGENTS.md](../../../AGENTS.md), and the human guide is [docs/vendors/kepware/](../../../docs/vendors/kepware/README.md).

## What it is

Kepware (PTC / Velotic; KEPServerEX, Kepware Server, ThingWorx Kepware Server/Edge) is a connectivity platform, **not an ERP**: it does not resolve kernel references, so nothing here registers under `foames_erp_adapters` and there is no adapter class. What the package provides is a read-only client for the Kepware **Configuration API** — the REST service on the Kepware server at `{base}/config/{version}/project/...` — and whitelisted reads that list its channels, devices, tag groups and tags. That inventory is what a site maps onto FoaMES machines and node maps; the live data itself still arrives through the existing gateways (Sparkplug B over MQTT, OPC UA, signed webhook), exactly as for Ignition.

`client.py` holds `ConfigClient` (pure, stdlib only, GET only) and `KepwareError`; `fake.py` is a scripted stand-in for tests; `reads.py` holds the whitelisted methods and `mcp_tools`. `foames/foames_adapters/rest_transport.py` is the shared urllib transport the REST adapters use. Site data lives on the single DocType **Kepware Settings**: base URL (HTTPS port included — 57512 on Kepware Server, 57513 on Kepware Edge), API version (`v1`), authentication (HTTP Basic or a bearer token; secrets are Password fields read with `get_password`), CA bundle and timeout.

## Package map

Modules that import nothing from Frappe, tested without a site: `client.py`, `fake.py` and `test_client.py`. Frappe side: `reads.py` (whitelisted reads and `mcp_tools`) and `doctype/kepware_settings/`.

## Rules specific to this adapter

- **Read-only by design, and stay that way.** The Configuration API accepts POST/PUT/DELETE project changes; nothing here may call them. Changing a running Kepware project is a separate, gated decision.
- **Written from PTC's public Configuration API documentation only.** Endpoint paths, the `common.ALLTYPES_*`/`servermain.*` property names and the Basic/bearer auth modes come from docs.ptc.com; the MIT `kepconfig` SDK covers the same API but is deliberately not a dependency (stdlib only, like every other adapter). Verify against a real server at deployment; that check is a deployment gate, not a blocker for synthetic development.
- **PTC's and Velotic's site terms bar automated reading.** A person reads the licences and agreements; agents must not fetch them. Keep it that way.
- **Credentials** are Password fields on Kepware Settings (`Password`, `Token`), read with `get_password`; never logged. Prefer a dedicated read-only Kepware user over the Administrator account, as PTC's documentation recommends.
- **No guessed paths.** The reads walk `channels → devices → tags`/`tag_groups` exactly as the endpoint mapping documents; collection answers are parsed tolerantly (`_rows`) because the API's envelope has varied across releases.

## Hooks, entry points and endpoints

| Item | Detail |
| --- | --- |
| `foames_mcp_tools` | `foames.foames_adapters.kepware.reads.mcp_tools` |
| Document method | `Kepware Settings.test_connection` |
| Whitelisted reads | `reads.list_channels`, `list_devices`, `list_tag_groups`, `list_tags`, `get_tag`; they need read on Kepware Settings |

There is no `foames_erp_adapters` entry and no outbox DocType.

## Tests

`test_client.py` runs without a site against `fake.py`; `doctype/kepware_settings/test_kepware_settings.py` is a site test (`IntegrationTestCase`) covering the settings validation and the client wiring. There is no Kepware system in the tests.
