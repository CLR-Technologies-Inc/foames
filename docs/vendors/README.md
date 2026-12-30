# Vendor guides

Everything specific to one vendor's product lives here, one folder per vendor. The pages in the parent folder describe FoaMES itself and stay vendor-neutral (External References and writing an adapter are in [../adapters.md](../adapters.md)); these pages say how FoaMES connects to a particular ERP, SCADA or other system. The matching guidance for coding agents sits next to each adapter's code, in `foames/foames_adapters/<vendor>/AGENTS.md`. Each folder starts with a `README.md` that is the vendor's landing page and links to the rest.

| Vendor | Kind | Start here | What it covers |
| --- | --- | --- | --- |
| SAP S/4HANA | ERP | [s4hana/](s4hana/README.md) | OData resolution, the posting outbox, inbound IDocs, day-to-day operation; [setup.md](s4hana/setup.md) for users, communication arrangements and OAuth; [postings.md](s4hana/postings.md) for confirmations, goods movements and cancellations |
| ERPNext | ERP | [erpnext/](erpnext/README.md) | Setup, reads, the ERPNext Outbox, roll-ups to Job Cards, following Job Cards, Workstation status and downtime, Quality Inspections |
| Acumatica | ERP, customer-hosted | [acumatica/](acumatica/README.md) | Contract REST API resolution and reads, OAuth setup, entity mappings; read-only |
| Odoo | ERP | [odoo/](odoo/README.md) | JSON-2 API resolution and reads, API-key setup, model mappings; read-only |
| Siemens Insights Hub (Opcenter Intelligence) | Industrial data platform | [insights_hub/](insights_hub/README.md) | Assets as references, machine production as time series, state changes as events, the outbox, setup on both sides |
| Emerson DeltaV Edge | DCS edge replica, read-only REST | [deltav_edge/](deltav_edge/README.md) | Graph entities as references, parameter values and history, alarms and batch events, entity-kind mappings, setup |
| Oracle Fusion Cloud SCM | ERP, read-only REST | [oracle_fusion/](oracle_fusion/README.md) | Items, work orders and work order operations as references and reads, entity mappings, OAuth 2.0 or basic setup |
| IBM Maximo Manage | EAM/CMMS, read-only OSLC REST API | [maximo/](maximo/README.md) | Object structures as references, oslc.where lookups, structure mappings, API key or MAXAUTH setup |
| Rockwell Plex Smart Manufacturing Platform | MES / MOM, on the [shared REST framework](../mes-adapters.md) | [plex/](plex/README.md) | Key, connection style, what the profile ships, system notes |
| Rockwell FactoryTalk ProductionCentre and PharmaSuite | MES / MOM, on the [shared REST framework](../mes-adapters.md) | [factorytalk_productioncentre/](factorytalk_productioncentre/README.md) | Key, connection style, what the profile ships, system notes |
| SAP Digital Manufacturing | MES / MOM, on the [shared REST framework](../mes-adapters.md) | [sap_dmc/](sap_dmc/README.md) | Key, connection style, what the profile ships, system notes |
| Dassault Systèmes DELMIA Apriso | MES / MOM, on the [shared REST framework](../mes-adapters.md) | [delmia_apriso/](delmia_apriso/README.md) | Key, connection style, what the profile ships, system notes |
| AVEVA Manufacturing Execution System | MES / MOM, on the [shared REST framework](../mes-adapters.md) | [aveva_mes/](aveva_mes/README.md) | Key, connection style, what the profile ships, system notes |
| Critical Manufacturing MES | MES / MOM, on the [shared REST framework](../mes-adapters.md) | [critical_manufacturing/](critical_manufacturing/README.md) | Key, connection style, what the profile ships, system notes |
| Tulip | MES / MOM, on the [shared REST framework](../mes-adapters.md) | [tulip/](tulip/README.md) | Key, connection style, what the profile ships, system notes |
| Aegis FactoryLogix | MES / MOM, on the [shared REST framework](../mes-adapters.md) | [aegis_factorylogix/](aegis_factorylogix/README.md) | Key, connection style, what the profile ships, system notes |
| Körber Werum PAS-X MES | MES / MOM, on the [shared REST framework](../mes-adapters.md) | [koerber_pasx/](koerber_pasx/README.md) | Key, connection style, what the profile ships, system notes |
| Proficy Smart Factory MES (Velotic) | MES / MOM, on the [shared REST framework](../mes-adapters.md) | [proficy/](proficy/README.md) | Key, connection style, what the profile ships, system notes |
| Fiix by Rockwell Automation | CMMS, read-only signed POST API | [fiix/](fiix/README.md) | Object classes as references, finds and lookups, entity-class mappings, setup |
| Ignition | SCADA | [ignition/](ignition/README.md) | Connecting an Ignition gateway through Sparkplug B, OPC UA or a gateway script |
| Kepware (PTC / Velotic) | Connectivity platform, read-only Configuration API | [kepware/](kepware/README.md) | Listing channels, devices, tag groups and tags to map onto machines and node maps; live data still via the gateways |
| WireGuard | Native VPN transport and read-only topology collector | [wireguard/](wireguard/README.md) | OS-managed tunnels alongside existing data paths, interface and peer observations, handshake limits |
| Bluesky and Tiled | Lab and beamline data acquisition, through a bridge | [bluesky/](bluesky/README.md) | Bluesky runs, live or from a Tiled catalog, as Measurement events with run provenance, for SPC |
| FreeCAD | CAD, read-only document inspection, through a bridge | [freecad/](freecad/README.md) | `.FCStd` object tree, placements and bounding boxes as a versioned manifest, isolated from Frappe |
| OpenFOAM | CFD solver, isolated runner + provider | [openfoam/](openfoam/README.md) | Version-pinned case runs as candidate validation evidence; solver never touches plant systems |
| Process historians: AVEVA PI, InfluxDB, Ignition Tag Historian, TimescaleDB and SQL | Historian, read-only, through a bridge | [historian/](historian/README.md) | Tag history as Measurement, Count, State and Message events, raw or aggregated, with incremental sync and backfill |
| MTConnect agents (CNC machine tools) | Machine data, read-only, through a bridge | [mtconnect/](mtconnect/README.md) | Execution state, part counts and alarms as State, Count, Alarm and Message events, following the agent's buffer by sequence |
| Open Industry Project simulator | Simulator, read-only, through a bridge | [open_industry/](open_industry/README.md) | PLC variables from the simulator over OPC UA or MQTT, as FoaMES machine events and a topology report |
| Onshape | CAD/PDM, read-only, in the app | [onshape/](onshape/README.md) | Revision-aware CAD references on Items, Work Orders and Job Cards, pinned to immutable versions |

A vendor's folder here has the same name as its package under `foames/foames_adapters/`, so the guide and the code are found the same way. A vendor with no adapter package (a SCADA product that connects through a gateway) has a folder here only; one served by a bridge outside the app has its code under `bridges/<vendor>/`.

## Adding a vendor

0. Read the vendor's public API documentation and published terms, and add its row to [../vendor-interoperability.md](../vendor-interoperability.md) first. That page says what may and may not be written from each vendor's material.
1. Create `docs/vendors/<vendor>/`, named like the adapter's package, with a `README.md` as the landing page. Split setup, operation and reference into further pages in the same folder once the landing page grows past what one reader wants to scroll.
2. Keep vendor-neutral material (the event shape, counter rules, the adapter contract, a framework several vendors share) in the parent `docs/` folder and link to it with a relative path such as `../../machine-data.md`. Put the agent-facing rules in the adapter's own `AGENTS.md`.
3. Add a discovery skill for it under [../agents/discovery/](../agents/discovery/README.md), from the template there; a test checks that every vendor folder here has one.
4. Add a row to the table above and to the Integrations section of the root [README.md](../../README.md) (moving it from Planned to Existing alpha if it was planned). Nothing else in `docs/` or the root `AGENTS.md` needs to change.
