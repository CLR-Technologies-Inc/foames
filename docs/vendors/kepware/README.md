# Kepware (PTC / Velotic)

Kepware — KEPServerEX, Kepware Server, ThingWorx Kepware Server and Kepware Edge —
is a connectivity platform: it talks to the PLCs and exposes the tags. FoaMES does
not replace that. Live machine data reaches FoaMES through the same gateways as
any other source — Sparkplug B over MQTT, OPC UA, or a signed webhook — see
[../ignition/](../ignition/README.md) for the wiring, which applies unchanged.

What the Kepware integration adds is the **Configuration API reader**: a
read-only client for the REST service the Kepware server itself runs, so FoaMES
can list the project's channels, devices, tag groups and tags. That inventory is
what a site needs to decide which Kepware tags map to which FoaMES machines and
node maps — the same role an Ignition tag tree plays, except Kepware publishes a
real API for it.

| Direction | What | How |
| --- | --- | --- |
| FoaMES reads Kepware | Channels, devices, tag groups, tags of the project | The Configuration API's GET endpoints under `/config/{version}/project/` |
| FoaMES reads tag values | Nothing through this integration | Kepware's live data goes through the Sparkplug B, OPC UA or webhook gateways |
| FoaMES writes Kepware | Nothing | The API accepts project changes; no write path ships here |

The client is written from PTC's public Configuration API documentation and uses
the Python standard library only. The MIT-licensed `kepconfig` SDK covers the same
API but is not a dependency. See
[../../vendor-interoperability.md](../../vendor-interoperability.md) for the record
of what was read and what remains unverified; live connectivity against a real
server is a deployment gate recorded there, not a claim made by this adapter.

## What the reader knows, and what you tell it

Everything lives on **Kepware Settings** (a single DocType):

- **Base URL** — the Configuration API address *including the HTTPS port*:
  `https://<server>:57512` on Kepware Server / KEPServerEX, `https://<server>:57513`
  on Kepware Edge. The API is reached as `<Base URL>/config/v1/`.
- **API Version** — `v1` on current releases.
- **Authentication** — HTTP **Basic** with a Kepware user name and password (PTC's
  documentation recommends a dedicated read-only user over the Administrator
  account), or a **Bearer Token** for servers joined to Active Directory.
- **CA Bundle Path** — when the server's certificate chains to a private CA.
- **Timeout** — per-request seconds.

The Configuration API must be enabled on the Kepware server (Kepware Configuration
Client → Administration icon → Settings → Configuration API Service) and its HTTPS
port opened in the Windows firewall for the Frappe host. Plain HTTP exists (ports
57412/57413) but the settings require `https://` — credentials must not travel
unencrypted.

## Reading the project

The whitelisted methods (desk, API and the MCP tools `foames_kepware_*`) need read
permission on Kepware Settings:

- `list_channels(limit)` — the project's channels, one per device driver
  connection.
- `list_devices(channel_name, limit)` — the devices under a channel.
- `list_tag_groups(channel_name, device_name, limit)` — a device's tag groups.
- `list_tags(channel_name, device_name, tag_group, limit)` — a device's own tags,
  or one group's tags when `tag_group` is given. Kepware nests most tags under
  groups, so walk both.
- `get_tag(channel_name, device_name, tag_name)` — one tag's full property set
  (address, data type, scan rate, access).

Answers carry the object's name, description and the driver-specific properties
the server reports (`servermain.TAG_ADDRESS`, `servermain.TAG_DATA_TYPE`, ...).
`limit` is clamped to the reader's maximum.

## Setup checklist

| Step | Where | Done when |
| --- | --- | --- |
| 1. Enable the Configuration API service on the Kepware server and open its HTTPS port to the Frappe host | Kepware server | `https://<server>:57512/config/v1/doc` answers in a browser on the Frappe host |
| 2. Create a read-only Kepware user (or note the bearer-token setup) | Kepware User Manager | The user signs in to the Configuration API |
| 3. Fill in **Kepware Settings**: Base URL, API Version, Authentication, credentials, CA Bundle if needed | FoaMES | The form saves |
| 4. Press **Test Connection** | FoaMES | "Connected to ..." is shown |
| 5. List channels, devices and tags; map the ones FoaMES needs onto machines and node maps | FoaMES | Machine Data Settings' node maps reference the chosen tags |

## Licensing and terms

The reader is Apache-2.0 and written from PTC's public documentation; using the
Configuration API requires a licensed Kepware product — each site brings its own.
PTC's and Velotic's website terms bar automated reading, so a person reads the
licences; nothing in this repository was fetched that way. The MIT `kepconfig`
SDK is an alternative client for the same API and is not bundled. See
[../../vendor-interoperability.md](../../vendor-interoperability.md) for the record.
