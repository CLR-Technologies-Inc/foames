# Digital twin support: ISO 23247 descriptors, conformance check, QIF and AutomationML

ISO 23247 is the ISO framework for digital twins in manufacturing. FoaMES already holds the twin's
parts (machines, signals, facility assets, the topology graph, the gateways and adapters); this
page covers what ties them to the standard's vocabulary and exchange formats:

- an **OME descriptor** on Machine, Signal Binding and Facility Asset;
- a **conformance check** that lists what keeps a site's twin from a complete picture;
- **QIF** results import, for metrology;
- **AutomationML** export and import of the topology.

The clause-by-clause mapping is the wiki's [ISO 23247 crosswalk](wiki/Reference-ISO-23247-crosswalk.md).

## OME descriptor

ISO 23247 calls each physical thing a twin represents an observable manufacturing element (OME).
Machine, Signal Binding and Facility Asset each have a collapsible **Digital Twin (ISO 23247)**
section:

| Field | Meaning | When empty |
| --- | --- | --- |
| OME Type | Personnel, Equipment, Material, Process, Facility, Environment, Product or Supporting Document (ISO 23247-3 clause 5) | Equipment on Machine and Signal Binding, Facility on Facility Asset |
| OME Identifier | The element's own identifier: asset tag, serial number | The record name |
| Sync Source | The connector, gateway or provider that keeps the record current | Machine: its machine events (by Source ID). Signal Binding: its provider. Facility Asset: the protocols of its building points |
| Twin Level | Digital Model, Digital Shadow or Digital Twin | Digital Shadow when a sync source exists, Digital Model when none does |

The twin levels follow the classification of Kritzinger et al., "Digital Twin in manufacturing: A
categorical literature review and classification", IFAC-PapersOnLine 51(11), 2018: a digital
model is kept by hand, a digital shadow receives data automatically, a digital twin exchanges data
automatically both ways. Declare Digital Twin yourself where a path back to the equipment exists;
FoaMES's own writes to equipment always pass a person through the [read-only gate](read-only-mode.md).

The time data last arrived comes from the record itself: Machine **Last Seen**, Signal Binding
**Last Value At**, and the newest **Last Value At** of a Facility Asset's building points.

`foames.foames_kernel.twin.get_ome_descriptors` (optional `doctype`) returns the descriptors of
every enabled record the caller may read.

## Conformance check

`foames.foames_kernel.twin.check_twin_conformance` (optional `doctype`, `stale_minutes`) returns a
summary (elements, how many are complete, counts by OME type, twin level and rule) and a list of
findings, each naming the record and the ISO 23247 clause it relates to:

| Rule | Severity | Raised when |
| --- | --- | --- |
| no-sync-source | Warning | The record has no device communication path, or is declared Digital Shadow or Digital Twin without one. A record declared Digital Model is kept by hand on purpose and needs none |
| never-synced | Warning | A sync source exists and no data has arrived yet |
| stale | Warning | The last data is older than the record's own threshold (Machine Data Settings for machines, the binding's or Topology Settings' threshold for signals, the building points' threshold for facility assets), else `stale_minutes` (default 15) |
| no-cross-system-link | Info | A Machine has no workstation, location, asset or current job External Reference |

The same two methods are MCP tools: `foames_get_ome_descriptors` and
`foames_check_twin_conformance`. Both need only read access on the records they describe.

## QIF measurement results

QIF (ANSI/DMSC QIF 3.0, ISO 23952) is the XML format coordinate measuring machines, vision systems
and inspection software write their results in. Import a results file against the machine that
measured, and each numeric characteristic measurement becomes a **Measurement** Machine Event:

```bash
curl -X POST https://foames.example.com/api/method/foames.foames_mes.qif_import.import_qif_results \
  -H "Authorization: token <api key>:<api secret>" \
  --data-urlencode machine=CMM-1 \
  --data-urlencode "qif=$(cat results.qif)"
```

Or attach the file on the desk and pass `file_url` instead of `qif`. Options: `unit_type`
(default Serial) names what a QIF serial number identifies; `name_prefix` is put in front of each
characteristic name; `dry_run=1` returns the events without storing them. The caller needs FoaMES
Operator, FoaMES Engineer or System Manager and read access to the machine, which needs a Source ID.

| QIF | Machine Event |
| --- | --- |
| The `CharacteristicItem`'s Name, else its designator | `name` (the measurement name SPC charts by) |
| `Value` and its unit attribute, else the file's primary linear or angular unit | `value`, `unit` |
| `TimeStamp`, else the results block's inspection end or start | `timestamp` (else the `timestamp` sent with the call's events, else now) |
| `ActualComponent` `SerialNumber` (of the measurement, or of the results block when it names one part) | `foames_unit`, so the [unit trace](unit-trace.md) shows it per part |
| Status, characteristic type and item id, nominal target, tolerance or tolerance zone | kept under `qif` in the event payload |

Each event id is built from the QIF document id (`QPId`) and the measurement ids, so importing the
same file twice stores each reading once. Measurements without a numeric value (attribute checks)
are listed under `skipped` with the reason. Measurements then feed [SPC](spc.md) like any gauge.

## AutomationML

AutomationML (IEC 62714) carries plant topology between engineering tools in CAEX XML.

**Export.** `foames.foames_topology.api.get_automationml` (the same `tenant`, `layers` and
`provider` filters as the other topology reads; `download=1` for the `.aml` file) writes the graph
you can see as one CAEX 3.0 document. Each asset is an `InternalElement` nested under its Part Of
parent, with a stable ID, the attributes `FoaMESAssetId`, `Kind`, `Layer`, `Status`, `LastSeen`,
`Tenant` and `Provider`, a role from the AutomationML base role library (Structure for sites,
areas and lines; Resource for other physical assets) and one `Connection` interface. Each link and
Signal Binding is an `InternalLink` named `<type>:<n>` (`Pipe:3`, `Measured At:7`).

**Import.** `foames.foames_topology.api.import_automationml` (POST; `aml` text or `file_url`,
`provider` default `automationml`, `tenant`, `retire_missing`, `dry_run`) reads CAEX 2.15 or 3.0
from any AutomationML tool and writes it as a topology [collector report](topology.md#collector-report)
from that provider:

| CAEX | Topology |
| --- | --- |
| `InternalElement` | Topology Asset: id from its `FoaMESAssetId` attribute, else `aml:` and its name path (`aml:Plant/Line 1/Robot R1`); title from its name |
| Nesting | Part Of |
| `Kind` attribute, else the role (Structure, Machine, Robot, Valve, Sensor, Pipe, Network, Resource), else Equipment | Kind |
| Other attributes and the CAEX ID | Attributes |
| `InternalLink` named after a link type or a binding label | That link type, or a Signal Binding |
| Any other `InternalLink` | Data Flow when an end is in the data layer; else by interface class (signal: Wiring, communication: Network, pipe or fluid: Pipe), else Material Flow |

Because the import is a collector report, it changes only assets its provider owns: what the
built-in sync, another provider or a person made is refused item by item, and links between
tenants are refused. A link whose end does not resolve is listed under `unreadable`. Needs FoaMES
Integration, FoaMES Engineer or System Manager.

Both readers refuse a document with a DOCTYPE or entity declaration. They were written from the
public QIF and CAEX documentation and contain no schema files from either.
