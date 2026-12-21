ISA-95 Part 2 alignment: a published map from each ISA-95 personnel, equipment, physical asset, material, process segment and operations schedule object to the FoaMES record that holds it.
B2MML connector: export equipment, material, personnel, process segments and Production Schedules as B2MML, and import plant hierarchies (as Machines) and operations schedules (as Draft Production Schedules) from any B2MML release; material and people go to adapters through the new `foames_b2mml_import` hook.
MCP tool `foames_export_b2mml` returns one ISA-95 information type as B2MML.
