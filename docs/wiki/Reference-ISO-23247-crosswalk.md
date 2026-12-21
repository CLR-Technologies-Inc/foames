ISO 23247, *Automation systems and integration: Digital twin framework for manufacturing*, sets out how a manufacturing digital twin is organised: which physical things it represents, which domains and entities it is built from, and how information moves between them. This page maps each part and clause to the FoaMES records, bridges and checks that carry it out on `main`.

The page cites clause numbers and titles and describes each one in its own words. The standard's text is copyrighted by ISO; read the clauses themselves from ISO or your national standards body. ISO 23247 is a framework, so a site states its own conformance for its own plant; the [conformance check](#checking-a-site) below gives that statement its evidence.

| Part | Title | Published |
| --- | --- | --- |
| ISO 23247-1 | Overview and general principles | 2021 |
| ISO 23247-2 | Reference architecture | 2021 |
| ISO 23247-3 | Digital representation of manufacturing elements | 2021 |
| ISO 23247-4 | Information exchange | 2021 |
| ISO 23247-5 | Digital thread for digital twin | 2026 |
| ISO 23247-6 | Digital twin composition | 2026 |

## Part 1: overview and general principles

### Observable manufacturing elements (clause 4.4)

An observable manufacturing element (OME) is a physical thing the twin represents. The records in the table below represent OMEs. Machine, Signal Binding and Facility Asset, the records that carry live data from equipment, also carry an **OME descriptor**: OME Type, OME Identifier, Sync Source, Twin Level, and the time data last arrived ([details](https://github.com/CLR-Technologies-Inc/foames/blob/main/docs/digital-twin.md)).

| Clause | OME | FoaMES records |
| --- | --- | --- |
| 4.4.1 | Personnel | User and the six FoaMES roles, SOP Acknowledgement and the training matrix, Recognition, Exposure Record |
| 4.4.2 | Equipment | Machine (with its Equipment Complexity Level and equipment register), Measuring Instrument, PID Component, Topology Asset, Signal Binding |
| 4.4.3 | Material | Lineside Bin, Material Queue and Material Queue Entry, Material Handling Profile, lots and batches in the unit trace |
| 4.4.4 | Process | Work Instruction and Work Instruction Run, Production Schedule and Scheduled Operation, Cycle Time Standard, PFMEA, Process Event Log |
| 4.4.5 | Facility | Facility Zone and Facility Asset, Cable Run, Crop Season plots |
| 4.4.6 | Environment | Building Point readings (temperature, humidity, pressure, air quality), Hazard Assessment, Exposure Sample |
| 4.4.7 | Product | Units in the unit trace (serial, batch, lot, container, work order), Unit Visit, Tech Transfer Package |
| 4.4.8 | Supporting document | Standard Operating Procedure, Work Instruction, PID Drawing, Validation Protocol, External Reference to ERP documents |

### Applications and benefits (clauses 4.2 and 4.3)

| Clause | Topic | FoaMES |
| --- | --- | --- |
| 4.2.1 | Real-time control | Floor View, andon calls and the suggestion rules; control actions stay with people through the [read-only gate](Explanation-Agents-suggest-people-act) |
| 4.2.2 | Off-line analytics | OEE periods, process mining (XES and OCEL export, discovery, conformance), the KPI roll-ups |
| 4.2.3 | Predictive maintenance | Maintenance Plan by calendar, run hours and meter, hourly maintenance suggestions |
| 4.2.4 | Health check | Topology findings (stale, unbound, dangling), the machine staleness check, building alarms |
| 4.2.5 | Engineering design | P&ID tag register with DEXPI import, AutomationML import and export, FreeCAD and Onshape inspection bridges |
| 4.2.6 | Production control | Finite-capacity Production Schedule, Work Instruction Runs, the ERP adapters' Job Card and order postings |
| 4.2.7 | Video surveillance | A camera system reports into the topology as a data-layer Event Stream through a collector; the video stays in the camera system |
| 4.3.1 | In-loop planning and validation | Simulation runs (Open Industry simulator bridge, OpenFOAM runner), PD Simulation Study, IQ/OQ/PQ protocols |
| 4.3.2 | Production scheduling assurance | Scheduling hooks and the material readiness and dry-line forecast |
| 4.3.3 | Understanding of manufacturing elements | The topology graph with its physical and data layers, and the OME descriptors |
| 4.3.4 | Dynamic risk management | Enterprise Risk with indicators, PFMEA action priority with observed occurrence, Safety Permit and lockout checks |
| 4.3.5 | Part and assembly traceability | Unit trace: each unit's machine visits, measurements and AI calls |
| 4.3.6 | Process traceability | Machine Events, the hash-chained Write Audit Log, Process Event Log |

### Requirements (clause 5.3)

| Clause | Requirement | How FoaMES meets it |
| --- | --- | --- |
| 5.3.1 | Accuracy | Counters store deltas and never invent production; SPC control charts; Calibration Record per Measuring Instrument |
| 5.3.2 | Communication | Signed webhook, MQTT, Sparkplug B, OPC UA, MTConnect, BACnet and Modbus, historian and Bluesky bridges |
| 5.3.3 | Data acquisition | Machine Event intake with per-source ids, gateways, collectors, QIF results import |
| 5.3.4 | Data analysis | OEE, SPC, process mining, the suggestion rules, the agents over MCP |
| 5.3.5 | Data integrity | Idempotent event ids, unique event keys, the hash-chained Write Audit Log, sealed Pending Writes |
| 5.3.6 | Extensibility | Registered adapters, `foames_topology_collectors`, `foames_mcp_tools` and the other [hooks](Reference-Hooks) |
| 5.3.7 | Granularity | Site, area, line, machine and instrument nesting in the topology; per-unit records in the unit trace |
| 5.3.8 | Identification | Machine Source ID, OME Identifier, External Reference keys, unit keys such as `serial:SN-0042`, topology asset ids |
| 5.3.9 | Management | Role permissions, record scope, Topology Tenant isolation, Connector Write Policy |
| 5.3.10 | Product life cycle | Life sciences NPI gates, Tech Transfer Package, validation and requalification, Deviation and CAPA |
| 5.3.11 | Security | HMAC-signed telemetry with per-collector secrets, the read-only gate, Password fields for secrets |
| 5.3.12 | Simulation | Simulation runs and the Open Industry simulator bridge |
| 5.3.13 | Synchronization | Last seen and last value times on every live record, the staleness checks, the OME descriptor's last sync time and the conformance check |
| 5.3.14 | Viewpoint | Floor View, Topology View, P&ID Viewer, role workspaces, Grafana and Mermaid exports |
| 5.3.15 | Hierarchical modelling | Part Of containment in the topology, Facility Zone trees, PID Component parents |

## Part 2: reference architecture

### Domains (clause 5.2)

| Clause | Domain | FoaMES |
| --- | --- | --- |
| 5.2.2 | Observable manufacturing domain | The plant itself, represented by the records in the OME table above |
| 5.2.3 | Device communication domain | `foames_mes` gateways (MQTT, Sparkplug B, OPC UA, signed webhook), `bridges/` (MTConnect, historian, BMS gateway, Bluesky and Tiled, Open Industry, topology collectors) |
| 5.2.4 | Digital twin domain | Machine state and OEE, SPC, the topology graph and its Signal Bindings, process mining, simulation |
| 5.2.5 | User domain | Floor View, workspaces and reports, Topology View, the MCP server and its agents, Grafana |

### Entities (clause 5.3)

| Clause | Entity | FoaMES |
| --- | --- | --- |
| 5.3.2 | Device communication entity | The gateways and bridges above; each record's Sync Source names the one that keeps it current |
| 5.3.3 | Digital twin entity | The FoaMES app on Frappe: the MES, topology, BMS, EHS, validation and unit trace modules |
| 5.3.4 | User entity | People on the desk and agents over MCP, each under role permissions |
| 5.3.5 | Cross-system entity | The ERP adapters (ERPNext, SAP S/4HANA, Insights Hub), the MES and MOM adapter framework, External Reference, the read-only gate and Write Audit Log |

### Functional entities (clause 6)

| Clause | Functional entities | FoaMES |
| --- | --- | --- |
| 6.2.1 | Data collection sub-entity | Event normalisation (`gateway/mapping.py`), counter delta rules, collector report checks, QIF and DEXPI readers |
| 6.2.2 | Device control sub-entity | Write bindings record what a signal acts on. FoaMES sends no tag writes or machine commands of its own; configured writes to other systems pass the read-only gate, which holds them for a person's sign-off or refuses them while the connector is read-only (the default for new sites and connectors) |
| 6.3.1 | Operation and management sub-entity | The topology sync, the staleness checks, the scheduler jobs, the conformance check |
| 6.3.2 | Application and service sub-entity | OEE, SPC, maintenance, scheduling, suggestions, process mining, simulation |
| 6.3.3 | Resource access and interchange sub-entity | The HTTP API, the MCP tools, the Grafana and Mermaid exports, AutomationML export |
| 6.4 | User interface | Desk forms, Floor View, Topology View, P&ID Viewer, reports |
| 6.5.1 | Data assurance | Unique event keys, hash-chained audit log, idempotent and sequenced ERP postings |
| 6.5.2 | Security support | Signed telemetry, record scope, tenant isolation, the write gate and electronic signatures |
| 6.5.3 | Data translation | The adapters, the event mapping, and the DEXPI, QIF, AutomationML, XES and OCEL readers and writers |

## Part 3: digital representation of manufacturing elements

Clause 4 describes how an OME is represented digitally, and clause 5 lists the information each kind carries. FoaMES stores that information on the records in the [OME table](#observable-manufacturing-elements-clause-44); the OME descriptor adds what the twin needs on top: which kind it is, its own identifier, its sync path, its twin level and its freshness.

| Clause | Information | Where it lives |
| --- | --- | --- |
| 5.2 | Personnel information | User, roles, SOP Acknowledgement, training matrix |
| 5.3 | Equipment information | Machine (identity, register, ECL, data source, OME descriptor), Measuring Instrument, PID Component |
| 5.4 | Material information | Lineside Bin, Material Queue, unit trace lots and batches |
| 5.5 | Process information | Work Instruction, Production Schedule, Cycle Time Standard, PFMEA |
| 5.6 | Facility information | Facility Zone, Facility Asset (with OME descriptor), Building Point |
| 5.7 | Environment information | Building Point readings, Exposure Record, Hazard Assessment |
| 5.8 | Product information | Unit trace, Machine Event unit fields, QIF results per serial number |
| 5.9 | Supporting document information | SOP, Work Instruction, PID Drawing, Validation Protocol |

## Part 4: information exchange

Part 4 describes four networks and what each one exchanges.

| Clause | Network | FoaMES |
| --- | --- | --- |
| 4.2, 5 | User network | HTTP API and MCP tools under token authentication and role permissions; Floor View and Topology View |
| 5.2 | Provisioning | Machine, Signal Binding and Facility Asset records with their OME descriptors; collector reports |
| 5.3 | On-demand status acquisition | `get_floor_snapshot`, the topology `overlay` and `trace`, `get_ome_descriptors` |
| 5.4 | Standardised exchange method | REST over HTTP with JSON, and MCP over Streamable HTTP |
| 5.5 | Verification of exchanged models | QIF results import for metrology; DEXPI for P&IDs |
| 5.6 | Security | Token authentication, role permissions, record scope, tenant isolation |
| 5.7 | Synchronization | Last sync time per OME, staleness checks, `check_twin_conformance` |
| 5.8 | Exchange of digital models | AutomationML (CAEX) import and export of the topology; DEXPI import; Mermaid and Grafana exports |
| 4.3, 6 | Service network | The ERP and MES adapters, External Reference, the outboxes |
| 4.4, 7 | Access network | Signed webhook, MQTT and Sparkplug B, MTConnect, OPC UA |
| 7.4, 7.5 | Synchronization and transaction method | Ordered, idempotent event intake; sequenced outbox postings |
| 7.7 | Security | HMAC-signed bodies with per-collector secrets and a time tolerance |
| 4.5, 8 | Proximity network | The bridges run next to the machines and sources they read; the MTConnect bridge holds unconfirmed batches in a local outbox |

### Exchange formats Part 4 names

| Format | Where Part 4 names it | FoaMES |
| --- | --- | --- |
| REST and HTTP | 5.4 (note) | The whole FoaMES API |
| STEP and QIF | 5.5 (note) | QIF: `foames.foames_mes.qif_import.import_qif_results` turns measurement results into Measurement events per characteristic and serial number. STEP: CAD tools stay the source of geometry; the FreeCAD and Onshape bridges read CAD document metadata |
| MTConnect | 7.2 (example) | `bridges/mtconnect`: read-only agent reader posting machine events |
| MQTT | 7.2 (example) | MQTT and Sparkplug B gateways |
| AutomationML | Annex A | `foames.foames_topology.api.get_automationml` and `import_automationml` |
| IEC 62443 | 5.6 and 7.7 (notes) | Signed telemetry, role permissions, the read-only gate; see [docs/authorization.md](https://github.com/CLR-Technologies-Inc/foames/blob/main/docs/authorization.md) |

OPC UA, Sparkplug B, BACnet and Modbus reach FoaMES through its own gateways and bridges; Part 4 leaves the choice of access-network protocol to the implementation.

## Parts 5 and 6: digital thread and composition

| Part | Clause | Topic | FoaMES |
| --- | --- | --- | --- |
| 5 | 4.3 | Structure of a digital thread | External Reference ties each FoaMES record to its counterpart in the ERP or engineering system (system key, reference type, external id); the unit trace links a unit's machine visits, measurements and AI calls into one thread |
| 5 | 5.2–5.5 | Digital thread entity: ledger, metadata, query | No separate thread service: the thread lives on the records and in the hash-chained Write Audit Log — which records each write through a gated connector or agent path, and each change to the read-only settings — and the read API and MCP tools answer the queries |
| 5 | 6.2–6.3 | Thread creation and ledger maintenance | Idempotent event intake (unique event keys) and sequenced postings keep the record; the daily checks and the conformance check validate links |
| 5 | 6.4 | Thread across the life cycle | NPI gates and the Tech Transfer Package carry a product from conceptual design through production planning; Work Instruction Runs, the unit trace and OEE cover production, operation and monitoring; Maintenance Plan covers maintenance support |
| 5 | 6.5 | Thread obsolescence | Not yet covered: FoaMES does not yet mark a thread link deprecated when its ERP or engineering record is superseded |
| 5 | 7.2–7.8 | Requirements: defining, publishing, searching, access, updates, management, interoperability | Unique event keys and idempotent intake for updates; the write gate for access control; registered adapters and collector reports for interoperability across systems without central control |
| 6 | 4 | Concept and benefits of composition | The topology graph composes the twins of machines, instruments, lines and facilities into one view |
| 6 | 5.2 | Integrated composition | One site graph: the built-in sync and the collectors write into the same register under one schema |
| 6 | 5.3 | Unified composition | Every provider reports the same collector report shape (`foames_topology/ingest.py`), so twins from different sources combine without translation |
| 6 | 5.4 | Federated composition | Topology Tenant isolation and per-provider ownership let each provider keep its own records while readers see one graph |
| 6 | 6 | Lifecycle of a composition | The topology sync and collector reports keep the composition current; the staleness checks and findings report when a component twin stops reporting |
| 6 | 7 | Requirements of compositions | `normalize_report` enforces them: provider ownership, managed-record rules, tenant isolation and link integrity before anything is written |
| 6 | 8 | Development procedure | AutomationML import brings in a composition built in an engineering tool; `get_automationml` exports the graph for one |

## Checking a site

Two read methods (and the matching MCP tools) report how complete a site's twin is:

| Method | MCP tool | Returns |
| --- | --- | --- |
| `foames.foames_kernel.twin.get_ome_descriptors` | `foames_get_ome_descriptors` | Each enabled Machine and Signal Binding, and each enabled, in-service Facility Asset, the caller may read, with OME type, identifier, sync source, last sync time and twin level |
| `foames.foames_kernel.twin.check_twin_conformance` | `foames_check_twin_conformance` | Findings, each with the clause it relates to: no device communication path, no data yet, stale data, no cross-system link; and a summary by OME type and twin level |

Use the check as evidence for a conformance statement and as a to-do list: every finding names the record to fix.
