These features are in open pull requests on the repository. They reach `main` when they merge, and this page then moves each one into the tutorials, guides and reference. Details may change in review, so plan a rollout once a feature is on `main`.

| Feature | What it will add | Pull request |
| --- | --- | --- |
| Unit trace | AI model calls and measurements recorded against each produced unit (serial, batch, lot, container or work order), with a Unit Trace report and a read-only MCP tool | [#178](https://github.com/CLR-Technologies-Inc/foames/pull/178) |
| Public demo | A single-server FoaMES site with the coffee example's records and one shared login, reset every 6 hours, with its Docker Compose stack and CI on x86-64 and Arm | [#274](https://github.com/CLR-Technologies-Inc/foames/pull/274) |
| OpenFOAM cancellation | Cancelling a simulation stops the running solver, with a short grace period for a clean shutdown | [#190](https://github.com/CLR-Technologies-Inc/foames/pull/190) |

Every feature that earlier releases listed here (read-only mode, enterprise risk management, finite-capacity scheduling, time projections, work instructions, PFMEA, process validation and qualification, commissioning, EHS, P&ID support, the topology graph, operator recognition, vendor discovery skills, lineside inventory, material queues, dry-line alerts, MPC and SPDX licence headers) is now on `main`.

To follow or comment on one, open its pull request. See [open pull requests](https://github.com/CLR-Technologies-Inc/foames/pulls) for the current list.
