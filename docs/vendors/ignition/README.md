# Ignition SCADA: connecting an Ignition gateway to FoaMES

Ignition (Inductive Automation) already talks to the PLCs. FoaMES does not replace that; it takes the machine data Ignition has and turns it into Machine Events, downtime, counts and OEE. There are three ways to connect, and a plant can use more than one. All three end in the same Machine Event records, so nothing downstream cares which path was used.

| Path | Ignition side | FoaMES side | Choose it when |
| --- | --- | --- | --- |
| Sparkplug B over MQTT | MQTT Transmission module (Cirrus Link) publishes tags to a broker, often Ignition's own MQTT Distributor | `bench --site <site> execute foames.foames_mes.gateway.sparkplug.run` | You have the Cirrus Link modules. Event-driven, reports by exception, carries data types and timestamps, and tells FoaMES when a node goes offline. The preferred path. |
| OPC UA | Ignition's built-in OPC UA server exposes every tag (enabled under Config, OPC UA, Server Settings) | `bench --site <site> execute foames.foames_mes.gateway.opcua.run` with the nodes mapped in Machine Data Settings | No MQTT modules. Polled, so set the poll interval to the slowest change you need to see. |
| Signed webhook | A gateway tag-change script or a scheduled script POSTs JSON with `system.net.httpClient()` | `POST /api/method/foames.foames_mes.api.ingest_machine_events` | You want Ignition's scripting to decide what counts as an event, or to batch events. |

The MQTT broker, user and TLS setting in Machine Data Settings serve both the plain MQTT gateway and the Sparkplug gateway.

## Sparkplug B

Ignition's MQTT Transmission module publishes on `spBv1.0/<group>/<message type>/<edge node>/<device>` with protobuf payloads. FoaMES decodes them itself (the Sparkplug B schema is public and small), learns metric aliases from NBIRTH and DBIRTH, and turns each metric into an event. No Sparkplug library is needed; only `paho-mqtt`.

1. In Machine Data Settings, fill in the MQTT broker and tick **Sparkplug B Enabled**. Set **Group ID** to limit the gateway to one Sparkplug group.
2. In MQTT Transmission, create a Transmitter whose tag folder holds one subfolder per machine. The subfolder name becomes the Sparkplug device id and is matched against the Machine's **Source ID** (or its code).
3. Name the tags inside each machine folder by the convention below, or map them explicitly.
4. Run the gateway as a supervised process.

### The naming convention

With the convention, a machine folder needs no configuration in FoaMES. The last segment of a metric name decides the event:

| Tag name (last segment) | Event |
| --- | --- |
| `state` | State. Strings are mapped through the usual aliases (run, fault, changeover, ...). For numeric states add a map row with a state map. |
| `good`, `scrap`, `count`, `total`, `parts`, `reject`, `bad`, `ng` | Count, with that counter name. Send the running total, not the increment. |
| `count/<name>` | Count with counter `<name>`. |
| `alarm` | Alarm. A numeric value is the code; anything else is text. |
| `message` | Message with the value as text. |
| any other numeric tag | Measurement named by the full metric path. |

Example tag folder on the edge node `Edge1`, published as device `press-1`:

```
press-1/
  state        (String)  "Running"
  good         (Int64)   120341
  scrap        (Int64)   871
  temperature  (Double)  72.5
```

### Explicit mapping

For tags that cannot be renamed, add rows to **Node and Metric Map** with source **Sparkplug B** and the path `<group>/<edge node>/<device>/<metric name>` (the group, or the device, may be left out). The row's machine, event type, counter or measurement name and state map then apply, exactly as for OPC UA nodes.

### What else the gateway does

- NBIRTH and DBIRTH values are recorded like data, so the first counts after a reconnect set the baseline. Counter deltas are computed by FoaMES, so a rebirth never invents production.
- NDEATH and DDEATH set the machines they cover to Unknown, which opens the usual staleness handling. A device under a dead edge node is covered when FoaMES has seen its birth.
- Each metric's own timestamp is used when Ignition sends one, otherwise the payload's.
- Host `STATE` messages and command messages (NCMD, DCMD) are ignored. FoaMES never writes tags.

## OPC UA

Enable Ignition's OPC UA server and give it a user. Ignition exposes tags as string node ids in namespace 2, for example `ns=2;s=[default]Line1/Press1/GoodCount` for a tag in the default tag provider. Add one row per tag under **Node and Metric Map** with source **OPC UA**, then run the OPC UA gateway. The endpoint is `opc.tcp://<gateway host>:62541/discovery` by default. Set Message Security Mode to `SignAndEncrypt` with a client certificate and trust it in Ignition: on the gateway, Config, OPC UA, Security, Server tab, select the certificate under **Quarantined Certificates** and choose Trust (the first connection attempt puts an unknown certificate there). See also [machine-data.md](../../machine-data.md#opc-ua-security).

## Webhook from a gateway script

A gateway tag-change script can post events as soon as a tag changes. Create Telemetry Collector Settings with the Machine Events audience and only the script's Machine source ids, then have the script sign each request with that collector's unique secret (HMAC-SHA256 of `<timestamp>.<body>`). Ignition scripts run in Jython, so the standard `hmac` and `hashlib` modules are available.

```python
# Gateway event script: Tag Change, on the tags you want to report.
import hashlib, hmac, time
import system

FOAMES = "https://foames.example.com/api/method/foames.foames_mes.api.ingest_machine_events"
SECRET = "this collector's unique webhook secret"


def post_events(events):
	body = system.util.jsonEncode({"events": events})
	ts = str(int(time.time()))
	signature = hmac.new(SECRET, ts + "." + body, hashlib.sha256).hexdigest()
	client = system.net.httpClient()
	client.post(
		FOAMES,
		data=body,
		headers={
			"Content-Type": "application/json",
			"X-FoaMES-Timestamp": ts,
			"X-FoaMES-Signature": signature,
		},
	)


# event.tagPath, newValue and previousValue are provided by Ignition
machine = str(event.tagPath).split("/")[-2]  # the machine folder
tag = str(event.tagPath).split("/")[-1]
value = newValue.value
if tag == "state":
	post_events([{"machine": machine, "type": "State", "state": value}])
elif tag in ("good", "scrap"):
	post_events([{"machine": machine, "type": "Count", "counter": tag, "value": value}])
```

The event shape is the same as for any other source; see [machine-data.md](../../machine-data.md).

## Checking that data arrives

1. In FoaMES, open the **Machine Event** list, filter on the machine and sort by timestamp. Events from the Sparkplug and MQTT gateways have source MQTT, OPC UA polls have source OPC UA, and gateway-script posts have source Webhook. **Processed** is ticked once the event has moved the machine's state or produced a delta; a **Processing Note** says why one was not.
2. A metric that produced no event at all was rejected before it was stored. The gateways log rejections (an unknown machine source id, an unknown state string, a non-numeric count) to the bench logs under `foames.sparkplug`, `foames.mqtt` and `foames.opcua`. The webhook returns them in its response under `rejected`.
3. The most common cause is the machine lookup: the Sparkplug device id, the MQTT topic segment or the script's `machine` field must equal the Machine's **Source ID** (which defaults to its code), and the Machine must not be disabled.
4. For Sparkplug, check that a DBIRTH was seen since the gateway started. Metrics published by alias only cannot be decoded until the gateway has seen the birth certificate that names them; forcing a rebirth from Ignition (or restarting the Transmitter) fixes it.
5. Counts show on the Floor View only after the second reading of a counter, because the first reading sets the baseline.

## What FoaMES does not do with Ignition

- It does not write tags or send commands. Control stays in Ignition.
- The app itself does not read Ignition's tag history. OEE is computed from the events FoaMES received. To bring in history (before the connection was made, or tags that are historised but not published), run the read-only [historian bridge](../historian/README.md#ignition-tag-historian), which reads the Tag Historian's SQL tables or a WebDev endpoint and posts the values with their original timestamps.
- The live paths above do not need the WebDev module or Ignition's Perspective or Vision; the Floor View is a Frappe page. An Ignition screen can embed Frappe pages or call the floor snapshot API if a plant wants one screen.

## Read-only mode

The Ignition connection is read-only by construction: FoaMES subscribes to Sparkplug B, reads OPC UA and receives webhooks, and never writes a tag or sends a command. In [read-only mode](../../read-only-mode.md) nothing changes for it. Should a site ever add a write to Ignition (a setpoint, a tag write), it must be registered in the `foames_write_actions` hook and requested through `write_gate.request_write`, so it waits for an operator's electronic sign-off while the connector is read-only.
