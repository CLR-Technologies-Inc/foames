**Goal:** bring a plant hierarchy and released work orders from an ERP or middleware into FoaMES as B2MML, and send FoaMES equipment, material, process segments and schedules back.

**You need:** FoaMES Engineer or System Manager, and an API key for scripted calls.

## 1. Preview the import

POST the document to `import_b2mml` without `apply`:

```bash
curl -s -X POST -H "Authorization: token $KEY:$SECRET" \
  --form "content=<plant.xml" \
  "$SITE/api/method/foames.foames_adapters.b2mml.api.import_b2mml"
```

The answer lists the machines it would create and update, the schedule rows, the counts per ISA-95 object and every warning. Equipment at a work unit level becomes a Machine, and its line comes from the nearest work center above it.

## 2. Import the equipment, then the schedule

Send the equipment document again with `apply=1`. Then send the operations schedule with `apply=1`. FoaMES creates a **Draft** Production Schedule with one row per segment requirement. Open it, check the rows, then **Build** and **Publish** as usual ([Production scheduling](https://github.com/CLR-Technologies-Inc/foames/blob/main/docs/scheduling.md)). Rows that name a machine FoaMES does not know keep their other machines, and the warning names the missing one.

## 3. Hand material and people to your ERP adapter

Material definitions, lots, persons and process segments go to the apps registered under the `foames_b2mml_import` hook ([Hooks](Reference-Hooks)). Register a function in your adapter app that takes `(doc, apply)` and creates the items or batches in your ERP when `apply` is true.

## 4. Export

```bash
curl -s -H "Authorization: token $KEY:$SECRET" \
  "$SITE/api/method/foames.foames_adapters.b2mml.api.export_b2mml?information=operations_schedule"
```

Use `information=equipment`, `material`, `personnel`, `process_segment` or `operations_schedule`, `line=` to narrow to one line, and `verb=` to choose the transaction (Sync by default; empty for the bare data element). Agents call the MCP tool `foames_export_b2mml`.

The mapping, clause by clause: [ISA-95 mapping](Reference-ISA-95-mapping).
