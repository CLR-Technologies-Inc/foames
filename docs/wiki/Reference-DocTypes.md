Every DocType FoaMES installs on `main`, grouped by module, with its fields as they are defined in the app. Settings (single DocTypes) are on [[Reference: Settings|Reference-Settings]]. Child tables are listed under the DocType that holds them.

This page is generated from the DocType JSON files on `main`. When the two disagree, the code wins.

## FoaMES Kernel

### External Reference

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| ERP System | `erp_system` | Data | required |
| Reference Type | `reference_type` | Select | Item, Unit of Measure, Batch, Serial Number, Work Order, Operation, Location, Stock Movement, Job Card, Bill of Materials, Routing, Workstation, Asset; required |
| External ID | `external_id` | Data | required |
| Label | `label` | Data | read only |
| Status | `status` | Select | Unverified, Resolved, Missing; read only; default `Unverified` |
| Last Resolved On | `last_resolved_on` | Datetime | read only |
| Reference Key | `reference_key` | Data | read only; unique |

## FoaMES MES

### Agent Suggestion

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Series | `naming_series` | Select | SUG-.YYYY.-; default `SUG-.YYYY.-` |
| Title | `title` | Data | required |
| Category | `category` | Select | Yield, Downtime, Quality, Release, Machine Data, Maintenance, ERP, Andon, Other; required |
| Severity | `severity` | Select | Info, Warning, Critical; default `Warning` |
| Status | `status` | Select | Open, Accepted, Dismissed, Done; default `Open` |
| Agent | `agent` | Data |  |
| Reference DocType | `reference_doctype` | Link | → DocType |
| Reference Name | `reference_name` | Dynamic Link | → reference_doctype |
| Suggestion | `suggestion` | Text Editor | required |
| Evidence | `evidence` | JSON |  |
| Rule Key | `rule_key` | Data | unique |
| Resolution | `resolution` | Small Text |  |
| Resolved By | `resolved_by` | Link | → User; read only |
| Resolved On | `resolved_on` | Datetime | read only |

### Andon Call

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Series | `naming_series` | Select | ANDON-.YYYY.-; default `ANDON-.YYYY.-` |
| Machine | `machine` | Link | → Machine; required |
| Call Type | `call_type` | Link | → Andon Call Type; required |
| Note | `note` | Small Text |  |
| Status | `status` | Select | Open, Acknowledged, Resolved, Cancelled; default `Open` |
| Raised At | `raised_at` | Datetime | required; default `Now` |
| Raised By | `raised_by` | Link | → User; read only |
| Acknowledged At | `acknowledged_at` | Datetime | read only |
| Acknowledged By | `acknowledged_by` | Link | → User; read only |
| Response (min) | `response_minutes` | Float | read only |
| Resolved At | `resolved_at` | Datetime | read only |
| Resolved By | `resolved_by` | Link | → User; read only |
| Resolution (min) | `resolution_minutes` | Float | read only |
| Resolution | `resolution` | Small Text |  |
| Acknowledge Target Escalated | `ack_escalated` | Check | read only; default `0` |
| Resolve Target Escalated | `resolve_escalated` | Check | read only; default `0` |

### Andon Call Type

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Code | `code` | Data | required; unique |
| Title | `title` | Data |  |
| Disabled | `disabled` | Check | default `0` |
| Acknowledge Within (min) | `acknowledge_within_minutes` | Int | default `5` |
| Resolve Within (min) | `resolve_within_minutes` | Int | default `30` |
| Escalation Severity | `escalation_severity` | Select | Warning, Critical; default `Warning` |

### Downtime Reason

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Code | `code` | Data | required; unique |
| Title | `title` | Data |  |
| Category | `category` | Select | Planned, Unplanned, Changeover, Breakdown, No Material, No Operator, Quality, Other; default `Unplanned` |
| Counts As Planned Downtime | `counts_as_planned` | Check | default `0` |

### Downtime Record

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Series | `naming_series` | Select | DT-.YYYY.-; default `DT-.YYYY.-` |
| Machine | `machine` | Link | → Machine; required |
| Reason | `reason` | Link | → Downtime Reason |
| Status | `status` | Select | Open, Closed; read only; default `Open` |
| Source | `source` | Select | Automatic, Manual; default `Manual` |
| Start | `start_time` | Datetime | required |
| End | `end_time` | Datetime |  |
| Duration (min) | `duration_minutes` | Float | read only |
| Notes | `notes` | Small Text |  |

### Machine

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Code | `code` | Data | required; unique |
| Title | `title` | Data |  |
| Machine Type | `machine_type` | Data |  |
| Line | `line` | Data |  |
| Status | `status` | Select | Unknown, Running, Idle, Down, Setup; read only; default `Unknown` |
| Last Seen | `last_seen` | Datetime | read only |
| Last Count At | `last_count_at` | Datetime | read only |
| Disabled | `disabled` | Check | default `0` |
| Ideal Cycle Time (s) | `ideal_cycle_seconds` | Float |  |
| Shift Start | `shift_start` | Time |  |
| Scheduled Minutes Per Day | `scheduled_minutes_per_day` | Float | default `480` |
| Shift Pattern | `shift_pattern` | Link | → Shift Pattern |
| Equipment Complexity Level (ECL) | `ecl` | Select | empty (not rated), 1, 2, 3, 4, 5 |
| ECL Equipment Class | `ecl_class` | Data | class id from the public ECL list, lower-case kebab-case |
| ECL Rationale | `ecl_rationale` | Small Text |  |
| Current Job Reference | `current_job_reference` | Link | → External Reference |
| Current Job Since | `current_job_since` | Datetime | read only |
| Source ID | `source_id` | Data | unique |
| Counter Rollover | `counter_rollover` | Int |  |
| ERP Workstation Reference | `workstation_reference` | Link | → External Reference |
| ERP Location Reference | `location_reference` | Link | → External Reference |
| ERP Asset Reference | `asset_reference` | Link | → External Reference |

### Machine Event

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Machine | `machine` | Link | → Machine; required |
| Event Type | `event_type` | Select | State, Count, Measurement, Alarm, Message; required |
| Timestamp | `timestamp` | Datetime | required |
| Source | `source` | Select | Webhook, MQTT, OPC UA, Manual, System; default `Manual` |
| State | `state` | Select | Unknown, Running, Idle, Down, Setup |
| Counter | `counter_name` | Data |  |
| Counter Value | `counter_value` | Float |  |
| Delta | `delta` | Float | read only |
| Measurement | `measurement_name` | Data |  |
| Value | `value` | Float |  |
| Text | `text` | Data |  |
| Processed | `processed` | Check | read only; default `0` |
| Processing Note | `processing_note` | Small Text | read only |
| Raw Payload | `payload` | JSON |  |
| Event Key | `event_key` | Data | unique |

### Machine Node Map (child table)

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Machine | `machine` | Link | → Machine; required |
| Source | `source` | Select | OPC UA, Sparkplug B; required; default `OPC UA` |
| Node ID or Metric Path | `node_id` | Data | required |
| Event Type | `event_type` | Select | State, Count, Measurement, Alarm, Message; required |
| Counter / Measurement Name | `name_or_counter` | Data |  |
| State Map | `state_map` | Small Text |  |

### Maintenance Plan

A preventive maintenance task for one machine or facility asset, due by calendar, run hours or counts

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Series | `naming_series` | Select | MPL-.#####; default `MPL-.#####` |
| Title | `title` | Data | required |
| Machine | `machine` | Link | → Machine; required unless a Facility Asset is set |
| Facility Asset | `facility_asset` | Link | → Facility Asset; for building equipment instead of a machine |
| Disabled | `disabled` | Check | default `0` |
| Status | `status` | Select | OK, Due Soon, Due, Overdue; read only; default `OK` |
| Open Work Order | `open_work_order` | Link | → Maintenance Work Order; read only |
| Trigger | `trigger_type` | Select | Calendar, Run Hours, Count; required; default `Calendar` |
| Interval | `interval` | Float | required |
| Counter | `counter_name` | Data |  |
| Due Soon At (%) | `warn_percent` | Percent | default `90` |
| Overdue After (%) | `grace_percent` | Percent | default `10` |
| Create Work Order When Due | `auto_create_work_order` | Check | default `0` |
| Last Service | `last_done_on` | Datetime |  |
| Last Work Order | `last_work_order` | Link | → Maintenance Work Order; read only |
| Meter Read At | `last_checked` | Datetime | read only |
| Used | `used` | Float | read only |
| Used (%) | `percent_used` | Percent | read only |
| Remaining | `remaining` | Float | read only |
| Due On | `due_on` | Datetime | read only |
| Downtime Reason | `downtime_reason` | Link | → Downtime Reason |
| Estimated Minutes | `estimated_minutes` | Float |  |
| Instructions | `instructions` | Text Editor |  |

### Maintenance Work Order

One service of a Maintenance Plan; completing it restarts the plan's meter

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Series | `naming_series` | Select | MWO-.YYYY.-; default `MWO-.YYYY.-` |
| Maintenance Plan | `maintenance_plan` | Link | → Maintenance Plan; required |
| Title | `title` | Data |  |
| Machine | `machine` | Link | → Machine; read only |
| Facility Asset | `facility_asset` | Link | → Facility Asset; read only |
| Status | `status` | Select | Open, In Progress, Completed, Cancelled; default `Open` |
| Assigned To | `assigned_to` | Link | → User |
| Due On | `due_on` | Datetime |  |
| Plan Status | `plan_status_at_raise` | Data | read only |
| Used Since Service | `meter_at_raise` | Float | read only |
| Started On | `started_on` | Datetime |  |
| Completed On | `completed_on` | Datetime |  |
| Completed By | `completed_by` | Link | → User; read only |
| Actual Minutes | `actual_minutes` | Float | read only |
| Downtime Record | `downtime_record` | Link | → Downtime Record; read only |
| Instructions | `instructions` | Text Editor |  |
| Findings | `findings` | Small Text |  |

### OEE Period

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Machine | `machine` | Link | → Machine; required |
| Shift | `shift` | Data |  |
| From | `from_time` | Datetime | required |
| To | `to_time` | Datetime | required |
| Planned Minutes | `planned_minutes` | Float | required |
| Ideal Cycle Time (s) | `ideal_cycle_seconds` | Float |  |
| Run Minutes | `run_minutes` | Float | read only |
| Planned Downtime (min) | `planned_downtime_minutes` | Float | read only |
| Unplanned Downtime (min) | `unplanned_downtime_minutes` | Float | read only |
| Unknown Minutes | `unknown_minutes` | Float | read only |
| Signal Coverage | `coverage` | Percent | read only |
| Good Count | `good_count` | Float | read only |
| Scrap Count | `scrap_count` | Float | read only |
| Availability | `availability` | Percent | read only |
| Performance | `performance` | Percent | read only |
| Quality | `quality` | Percent | read only |
| OEE | `oee` | Percent | read only |

### Shift Pattern

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Pattern Name | `pattern_name` | Data | required; unique |
| Description | `description` | Small Text |  |
| Shifts | `shifts` | Table | → Shift Pattern Shift; required |
| Non-Working Days | `holidays` | Table | → Shift Pattern Holiday |

### Shift Pattern Holiday (child table)

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Date | `holiday_date` | Date | required |
| Description | `description` | Data |  |

### Shift Pattern Shift (child table)

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Shift | `shift_name` | Data | required |
| Start | `start_time` | Time | required |
| Minutes | `duration_minutes` | Float | required; default `480` |
| Monday | `monday` | Check | default `1` |
| Tuesday | `tuesday` | Check | default `1` |
| Wednesday | `wednesday` | Check | default `1` |
| Thursday | `thursday` | Check | default `1` |
| Friday | `friday` | Check | default `1` |
| Saturday | `saturday` | Check | default `0` |
| Sunday | `sunday` | Check | default `0` |

### SOP Acknowledgement

A person's record that they read, or were trained on, one SOP revision

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| SOP Revision | `sop` | Link | → Standard Operating Procedure; required |
| SOP Code | `sop_code` | Data | read only |
| Revision | `revision` | Int | read only |
| User | `user` | Link | → User; required |
| Method | `method` | Select | Read and Understood, Trained, Trained and Assessed; required; default `Read and Understood` |
| Acknowledged On | `acknowledged_on` | Datetime | read only |
| Recorded By | `recorded_by` | Link | → User; read only |
| Note | `note` | Small Text |  |

### SOP Applicability (child table)

Where an SOP applies: a machine, every machine on a line, or a process step in the ERP

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Machine | `machine` | Link | → Machine |
| Line | `line` | Data |  |
| Process Reference | `external_reference` | Link | → External Reference |
| Note | `note` | Data |  |

### SOP Approval (child table)

One sign-off an SOP revision needs: a role, and who signed for it and when

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Role | `role` | Link | → Role; required |
| Meaning | `meaning` | Select | Reviewed, Approved, Quality Approved; required; default `Approved` |
| Signed By | `signed_by` | Link | → User; read only |
| Signed On | `signed_on` | Datetime | read only |
| Comment | `comment` | Small Text | read only |

### SOP Training Role (child table)

A role whose users must acknowledge an SOP

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Role | `role` | Link | → Role; required |

### Standard Operating Procedure

One revision of a controlled standard operating procedure

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| SOP Code | `sop_code` | Data | required |
| Revision | `revision` | Int | read only |
| Title | `title` | Data | required |
| Category | `category` | Select | Operations, Quality, Safety, Maintenance, Engineering, Other; default `Operations` |
| Status | `status` | Select | Draft, In Review, Approved, Effective, Superseded, Obsolete; read only; default `Draft` |
| Document Owner | `document_owner` | Link | → User |
| Prepared By | `prepared_by` | Link | → User; read only |
| Supersedes | `supersedes` | Link | → Standard Operating Procedure; read only |
| Superseded By | `superseded_by` | Link | → Standard Operating Procedure; read only |
| Purpose | `purpose` | Small Text |  |
| Scope | `scope` | Small Text |  |
| Responsibilities | `responsibilities` | Small Text |  |
| Procedure | `procedure` | Text Editor | required |
| References | `references` | Small Text |  |
| Controlled Copy | `attachment` | Attach |  |
| Change Summary | `change_summary` | Small Text |  |
| Applies To | `applies_to` | Table | → SOP Applicability |
| Approvals | `approvals` | Table | → SOP Approval |
| Effective On | `effective_on` | Date |  |
| Review Every (Months) | `review_interval_months` | Int | default `12` |
| Last Reviewed On | `last_reviewed_on` | Date | read only |
| Next Review On | `next_review_on` | Date | read only |
| Review Status | `review_status` | Select | Current, Review Due Soon, Review Overdue; read only |
| Retired On | `retired_on` | Date | read only |
| Retire Reason | `retire_reason` | Small Text | read only |
| Requires Acknowledgement | `requires_acknowledgement` | Check | default `1` |
| Training Roles | `training_roles` | Table MultiSelect | → SOP Training Role |
| Acknowledge Within (Days) | `acknowledge_within_days` | Int | default `14` |

## FoaMES Process Mining

### Event Log Source

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Source Name | `source_name` | Data | required; unique |
| Enabled | `enabled` | Check | default `1` |
| Source DocType | `source_doctype` | Data | required |
| Case Field | `case_field` | Data | required |
| Activity Field | `activity_field` | Data |  |
| Fixed Activity | `fixed_activity` | Data |  |
| Timestamp Field | `timestamp_field` | Data | required |
| End Timestamp Field | `end_timestamp_field` | Data |  |
| Resource Field | `resource_field` | Data |  |
| Filters | `filters` | Small Text |  |
| Attribute Fields | `attribute_fields` | Data |  |
| Object Fields | `object_fields` | Data |  |
| Description | `description` | Small Text |  |

### Process Event Log

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Title | `title` | Data | required |
| Status | `status` | Select | Draft, Extracted, Failed; read only; default `Draft` |
| From | `from_time` | Datetime |  |
| To | `to_time` | Datetime |  |
| Include built-in machine and downtime events | `include_built_in` | Check | default `1` |
| Event Log Sources | `sources` | Table | → Process Event Log Source |
| Events | `event_count` | Int | read only |
| Cases | `case_count` | Int | read only |
| Variants | `variant_count` | Int | read only |
| Activities | `activity_count` | Int | read only |
| Extracted On | `extracted_on` | Datetime | read only |
| Note | `extraction_note` | Small Text | read only |
| Events (JSON) | `events_json` | JSON | read only |

### Process Event Log Source (child table)

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Event Log Source | `source` | Link | → Event Log Source; required |

## FoaMES BMS

Building management: facility zones and assets, building points with their alarm limits, readings and alarms. See [docs/building-management.md](https://github.com/CLR-Technologies-Inc/foames/blob/main/docs/building-management.md).

### Facility Zone

A site, building, floor, room, area, field or plot, as a tree

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Zone Name | `zone_name` | Data | required; unique |
| Zone Type | `zone_type` | Select | Site, Building, Floor, Room, Area, Utility Yard, Outdoor, Field, Plot, Pasture, Animal Housing, Water Source; default `Area` |
| Parent Zone | `parent_facility_zone` | Link | → Facility Zone |
| Is Group | `is_group` | Check |  |
| Production Line | `line` | Data |  |
| Floor Area (m²) | `floor_area` | Float |  |
| Disabled | `disabled` | Check |  |
| Boundary | `boundary` | Geolocation | GeoJSON outline drawn on the map |
| Boundary Area (ha) | `boundary_area_ha` | Float | read only; calculated from the boundary |
| Description | `description` | Small Text |  |

### Facility Asset

A piece of facility equipment or a utility system the BMS watches: a chiller, RTU, meter, lighting panel, server room or hazmat store

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Asset ID | `asset_name` | Data | required; unique |
| Title | `title` | Data |  |
| System | `system` | Select | HVAC, Air Handling Unit, Rooftop Unit, Chiller, Cooling Tower, Boiler, Chilled Water, Heating Hot Water, Steam, Domestic Water, Process Water, Wastewater, Compressed Air, Electricity, Natural Gas, Lighting, Server Room, Hazardous Material Storage, Fire and Life Safety, Other; required |
| Located In | `zone` | Link | → Facility Zone |
| Serves | `serves_zone` | Link | → Facility Zone |
| Status | `status` | Select | Unknown, Normal, Alarm, Stale, Out of Service; read only; default `Unknown` |
| Out of Service | `out_of_service` | Check |  |
| Disabled | `disabled` | Check |  |
| Active Alarms | `active_alarms` | Int | read only |
| Brick Class | `equipment_class` | Data |  |
| Haystack Tags | `haystack_tags` | Small Text |  |
| Manufacturer | `manufacturer` | Data |  |
| Model | `model_number` | Data |  |
| Serial Number | `serial_number` | Data |  |
| Hazard Assessment | `hazard_assessment` | Link | → Hazard Assessment |
| Stored Materials | `stored_materials` | Small Text |  |
| Notes | `notes` | Small Text |  |

### Building Point

One value a building controller or meter reports: a sensor, setpoint, status, command, alarm or meter (BACnet object, Modbus register or historian tag)

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Point ID | `point_id` | Data | required; unique |
| Title | `title` | Data |  |
| Facility Asset | `facility_asset` | Link | → Facility Asset; required |
| System | `system` | Data | read only; from facility_asset.system |
| Point Type | `point_type` | Select | Sensor, Setpoint, Status, Command, Alarm, Meter; required; default `Sensor` |
| Value Kind | `value_kind` | Select | Analog, Binary, Multistate; default `Analog` |
| Quantity | `quantity` | Select | Temperature, Humidity, Pressure, Differential Pressure, Flow, Level, Power, Energy, Current, Voltage, Volume, Mass, pH, Conductivity, Concentration, CO2, Run Status, Position, Speed, Occupancy, Leak, Other |
| Unit | `unit` | Data |  |
| Disabled | `disabled` | Check |  |
| Protocol | `protocol` | Select | BACnet/IP, Modbus TCP, Historian, Ignition, OPC UA, MQTT, Manual, Other |
| Address | `address` | Data |  |
| Brick Class | `brick_class` | Data |  |
| Haystack Tags | `haystack_tags` | Small Text |  |
| Utility | `utility` | Select | Electricity, Natural Gas, Water, Wastewater, Chilled Water, Heating Hot Water, Steam, Compressed Air |
| Meter Mode | `meter_mode` | Select | Totalizer, Rate; default `Totalizer` |
| Rollover Value | `rollover` | Float |  |
| Rate Per | `rate_time_base` | Select | Hour, Minute, Second; default `Hour` |
| Max Gap (min) | `max_gap_minutes` | Int |  |
| Limits | `limits` | Table | → Building Point Limit |
| Deadband | `deadband` | Float |  |
| Stale After (min) | `stale_after_minutes` | Int |  |
| Stale Priority | `stale_priority` | Select | Critical, High, Medium, Low; default `Medium` |
| Last Value | `last_value` | Float | read only |
| Last Reading At | `last_value_at` | Datetime | read only |
| Last Quality | `last_quality` | Select | Good, Uncertain, Bad; read only |
| Condition | `alarm_condition` | Data | read only; default `Normal` |
| Open Alarm | `open_alarm` | Link | → Building Alarm; read only |

### Building Point Limit (child table)

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Limit | `limit_type` | Select | High High, Low Low, High, Low, Alarm State; required |
| Value | `value` | Float |  |
| Priority | `priority` | Select | Critical, High, Medium, Low; required; default `Medium` |
| On Delay (s) | `delay_seconds` | Int |  |

### Building Point Reading

One reading of a Building Point, as a gateway or historian sent it

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Point | `point` | Link | → Building Point; required |
| Timestamp | `timestamp` | Datetime | required |
| Value | `value` | Float |  |
| Quality | `quality` | Select | Good, Uncertain, Bad; default `Good` |
| Source | `source` | Select | Webhook, Manual, Import; default `Manual` |
| Reading Key | `reading_key` | Data | unique; read only |

### Building Alarm

A building point past one of its limits or no longer reporting, from raise to acknowledgement and return to normal

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Series | `naming_series` | Select | BAL-.YYYY.-; default `BAL-.YYYY.-` |
| Point | `point` | Link | → Building Point; required |
| Facility Asset | `facility_asset` | Link | → Facility Asset; read only |
| System | `system` | Data | read only |
| Zone | `zone` | Link | → Facility Zone; read only |
| Status | `status` | Select | Active, Acknowledged, Returned, Closed; read only; default `Active` |
| Priority | `priority` | Select | Critical, High, Medium, Low; read only |
| Condition | `alarm_condition` | Data | read only |
| Raised At | `raised_at` | Datetime | read only |
| Value At Raise | `value_at_raise` | Float | read only |
| Limit | `limit_value` | Float | read only |
| Unit | `unit` | Data | read only |
| Worst Value | `worst_value` | Float | read only |
| Last Value | `last_value` | Float | read only |
| Returned To Normal At | `returned_at` | Datetime | read only |
| Acknowledged By | `acknowledged_by` | Link | → User; read only |
| Acknowledged At | `acknowledged_at` | Datetime | read only |
| Closed At | `closed_at` | Datetime | read only |
| Hazard Assessment | `hazard_assessment` | Link | → Hazard Assessment; read only |
| Note | `note` | Small Text |  |

## FoaMES Agriculture

Farm records: crop plans, crop seasons on plots and their dated tasks, livestock groups, the feed and manure transfers between plots and livestock, crop input applications, animal treatments, agricultural water tests, and deforestation-free lot records. See [docs/agriculture.md](https://github.com/CLR-Technologies-Inc/foames/blob/main/docs/agriculture.md).

### Crop Plan

A crop's season template: its length, spacing, produce and the dated tasks every season of it follows

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Plan Name | `plan_name` | Data | required; unique |
| Crop | `crop` | Data | required |
| Variety | `variety` | Data |  |
| Scientific Name | `scientific_name` | Data |  |
| Use | `crop_use` | Select | Harvest, Forage, Shade, Cover; default `Harvest` |
| Cycle | `cycle_type` | Select | Annual, Biennial, Perennial; default `Annual` |
| Season Length (days) | `period_days` | Int | required |
| Row Spacing (m) | `row_spacing_m` | Float |  |
| Plant Spacing (m) | `plant_spacing_m` | Float |  |
| Produce | `produce` | Link | → External Reference |
| Raw Manure Interval (days) | `raw_manure_interval_days` | Int | days raw manure needs before the season's end; a closer Farm Transfer warns |
| EUDR Commodity | `eudr_commodity` | Select | Coffee, Cocoa, Oil Palm, Rubber, Soya, Wood |
| Rarely Consumed Raw | `rarely_consumed_raw` | Check | on the list in 21 CFR 112.2(a)(1) |
| On the Food Traceability List | `food_traceability_list` | Check | the season lot is the traceability lot code |
| Disabled | `disabled` | Check |  |
| Tasks | `tasks` | Table | → Crop Plan Task (task, work instruction, start day, end day, notes) |
| Description | `description` | Text |  |

### Crop Season

One season of a crop plan on its plots: dated tasks carried out as work-instruction runs, under one season lot

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Title | `title` | Data |  |
| Crop Plan | `crop_plan` | Link | → Crop Plan; required |
| Crop | `crop` | Data | read only; from the plan |
| Use | `crop_use` | Data | read only; from the plan |
| Status | `status` | Select | Planned, Active, Completed, Cancelled; default `Planned` |
| Start Date | `start_date` | Date | required |
| End Date | `end_date` | Date | read only |
| Season Lot | `lot_id` | Data | unique; the season's name when empty |
| Planted Area (ha) | `total_area_ha` | Float | read only |
| Harvest Hold Until | `harvest_hold_until` | Date | read only; the latest Harvest From of the season's Crop Input Applications |
| EUDR Commodity | `eudr_commodity` | Data | read only; from the plan |
| Plots | `plots` | Table | → Crop Season Plot (plot → Facility Zone, area, planted quantity and unit) |
| Tasks | `tasks` | Table | → Crop Season Task (task, work instruction, planned start and end, status, run → Work Instruction Run) |
| Country of Production | `eudr_country` | Link | → Country |
| Producer | `eudr_producer` | Data |  |
| Land Check | `eudr_land_check` | Select | Not Checked, Deforestation-free, Deforested After Cutoff; default `Not Checked` |
| Legality Check | `eudr_legality_check` | Select | Not Checked, Legally Produced, Not Legally Produced; default `Not Checked` |
| Statement Reference | `eudr_reference` | Data | due diligence statement reference or simplified declaration identifier |
| Verification Number | `eudr_verification` | Data |  |
| Evidence | `eudr_evidence` | Attach |  |
| Notes | `notes` | Text |  |

### Livestock Group

A herd, flock or single animal: its animals, where it grazes and is housed, and its care tasks run as work instructions

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Group Name | `group_name` | Data | required; unique |
| Species | `species` | Select | Cattle, Goat, Sheep, Pig, Poultry, Camel, Horse, Donkey, Mule, Rabbit, Fish, Bees, Other; required |
| Breed | `breed` | Data |  |
| Purpose | `purpose` | Select | Dairy, Meat, Eggs, Breeding, Draught, Manure, Mixed; default `Mixed` |
| Status | `status` | Select | Active, Closed; default `Active` |
| Head Count | `head_count` | Int | counted from the Active animals when listed |
| TLU per Head | `tlu_per_head` | Float | from the species when empty |
| Total TLU | `total_tlu` | Float | read only |
| Group Lot | `lot_id` | Data | unique across groups and seasons; the group's name when empty |
| Produce | `produce` | Link | → External Reference |
| Current Zone | `current_zone` | Link | → Facility Zone; read only |
| Current Stocking Rate (TLU/ha) | `current_stocking_rate` | Float | read only |
| Placements | `placements` | Table | → Livestock Placement (type Grazing or Housing, zone → Facility Zone, from, to, head, area, stocking rate) |
| Animals | `animals` | Table | → Livestock Animal (tag, national ID and scheme, name, sex, birth date, dam and sire tags, status, status date, withdrawal until, notes) |
| Milk Withdrawal Until | `milk_hold_until` | Date | read only; from the group's Livestock Treatments |
| Meat Withdrawal Until | `meat_hold_until` | Date | read only; from the group's Livestock Treatments |
| Care Tasks | `tasks` | Table | → Crop Season Task (task, work instruction, planned start and end, status, run → Work Instruction Run) |
| Country of Production | `eudr_country` | Link | → Country |
| Producer | `eudr_producer` | Data |  |
| Land Check | `eudr_land_check` | Select | Not Checked, Deforestation-free, Deforested After Cutoff; default `Not Checked` |
| Legality Check | `eudr_legality_check` | Select | Not Checked, Legally Produced, Not Legally Produced; default `Not Checked` |
| Statement Reference | `eudr_reference` | Data | due diligence statement reference or simplified declaration identifier |
| Verification Number | `eudr_verification` | Data |  |
| Evidence | `eudr_evidence` | Attach |  |
| Notes | `notes` | Text |  |

### Farm Transfer

One movement in the farm cycle: feed from a plot to livestock, or manure from livestock back onto a plot, with its lots

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Transfer Type | `transfer_type` | Select | Feed, Manure; required |
| Date | `transfer_date` | Date | required; default today |
| Livestock Group | `livestock_group` | Link | → Livestock Group; required |
| Crop Season | `crop_season` | Link | → Crop Season |
| Plot | `facility_zone` | Link | → Facility Zone; the season's plot when it has one |
| Item | `item` | Link | → External Reference |
| Quantity | `quantity` | Float | required |
| Unit | `uom` | Data | default `kg` |
| Quantity (kg) | `quantity_kg` | Float | read only |
| Composted | `composted` | Check | manure only |
| Nitrogen (kg N) | `nitrogen_kg` | Float |  |
| Phosphorus (kg P) | `phosphorus_kg` | Float |  |
| Potassium (kg K) | `potassium_kg` | Float |  |
| Source Lot | `source_lot` | Data | read only |
| Destination Lot | `destination_lot` | Data | read only |
| Work Instruction Run | `work_instruction_run` | Link | → Work Instruction Run |
| Notes | `notes` | Small Text |  |

### Crop Input Application

One crop protection or fertilizer application on a season's plot, with its re-entry time and harvest date

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Crop Season | `crop_season` | Link | → Crop Season; required |
| Plot | `facility_zone` | Link | → Facility Zone; one of the season's plots |
| Applied At | `applied_at` | Datetime | required; default now |
| Input Type | `input_type` | Select | Insecticide, Fungicide, Herbicide, Nematicide, Rodenticide, Growth Regulator, Fertilizer, Soil Amendment, Other; required |
| Product | `product_name` | Data | required |
| Registration Number | `registration_number` | Data |  |
| Active Ingredient | `active_ingredient` | Data |  |
| Target | `target` | Data |  |
| Rate | `rate` | Float |  |
| Rate Unit | `rate_uom` | Data |  |
| Area Treated (ha) | `area_treated_ha` | Float |  |
| Quantity Used | `quantity_used` | Float |  |
| Quantity Unit | `quantity_uom` | Data |  |
| Restricted-entry Interval (hours) | `reentry_interval_hours` | Float |  |
| Re-entry From | `reentry_from` | Datetime | read only |
| Pre-harvest Interval (days) | `preharvest_interval_days` | Int |  |
| Harvest From | `harvest_from` | Date | read only |
| National List Status | `national_list_status` | Select | Not Checked, Allowed, Restricted, Prohibited; default `Not Checked` |
| Applicator | `applicator` | Data |  |
| Applicator Licence | `applicator_license` | Data |  |
| Weather | `weather` | Small Text |  |
| Work Instruction Run | `work_instruction_run` | Link | → Work Instruction Run |
| Notes | `notes` | Small Text |  |

### Livestock Treatment

One veterinary treatment of an animal or a whole livestock group, with its milk and meat withdrawal dates

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Livestock Group | `livestock_group` | Link | → Livestock Group; required |
| Animal Tag | `animal_tag` | Data | blank for the whole group |
| Treated On | `treated_on` | Date | required; default today |
| Reason | `reason` | Data |  |
| Product | `product_name` | Data | required |
| Active Ingredient | `active_ingredient` | Data |  |
| Registration Number | `registration_number` | Data |  |
| Dose | `dose` | Data |  |
| Route | `route` | Select | Oral, Injection, Topical, Intramammary, In Feed, In Water, Other |
| Milk Withdrawal (days) | `milk_withdrawal_days` | Int |  |
| Milk Withdrawal Until | `milk_until` | Date | read only |
| Meat Withdrawal (days) | `meat_withdrawal_days` | Int |  |
| Meat Withdrawal Until | `meat_until` | Date | read only |
| Prescribed By | `prescribed_by` | Data |  |
| Prescription Reference | `prescription_reference` | Data | prescription or Veterinary Feed Directive number |
| Notes | `notes` | Small Text |  |

### Agricultural Water Test

One test of an agricultural water source for generic E. coli

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Water Source | `water_source` | Link | → Facility Zone of type Water Source; required |
| Water Use | `water_use` | Select | Growing, Harvest and Post-harvest; required |
| Sampled On | `sampled_on` | Date | required; default today |
| Result Date | `result_date` | Date |  |
| Generic E. coli (CFU or MPN per 100 mL) | `e_coli_per_100ml` | Float |  |
| Result | `result` | Data | read only; Awaiting Result, Recorded, No Detectable E. coli, Do Not Use |
| Method | `method` | Data |  |
| Laboratory | `laboratory` | Data |  |
| Notes | `notes` | Small Text |  |

## FoaMES Adapters

### ERPNext Outbox

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Operation | `operation` | Select | Material Transfer for Manufacture, Manufacture, Material Consumption for Manufacture, Job Card Time Log, Job Card Production Log, Work Order Status, Workstation Status, Downtime Entry, Asset Repair, Quality Inspection; required |
| Status | `status` | Select | Queued, Sending, Retry, Posted, Failed, Cancelled; read only; default `Queued` |
| Sequence Group | `sequence_group` | Data |  |
| Idempotency Key | `idempotency_key` | Data | required; unique |
| ERPNext Document Type | `erp_doctype` | Data | read only |
| ERPNext Document | `erp_document` | Data | read only |
| External Reference | `external_reference` | Link | → External Reference; read only |
| Source Type | `reference_doctype` | Link | → DocType |
| Source | `reference_name` | Dynamic Link | → reference_doctype |
| Attempts | `attempts` | Int | read only; default `0` |
| Next Attempt | `next_attempt_at` | Datetime | read only |
| Last Attempt | `last_attempt_at` | Datetime | read only |
| Posted On | `posted_on` | Datetime | read only |
| Last Error | `last_error` | Small Text | read only |
| Error Details | `error_details` | Code | read only |
| Payload | `payload` | Code | required |
| Response | `response` | Code | read only |

### Insights Hub Entity Mapping (child table)

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Reference Type | `reference_type` | Select | Item, Unit of Measure, Batch, Serial Number, Work Order, Operation, Location, Stock Movement, Job Card, Bill of Materials, Routing, Workstation, Asset; required |
| Service | `service` | Data | required |
| Resource | `resource` | Data | required |
| Lookup | `lookup` | Select | Path, Filter; required; default `Path` |
| Key Fields | `key_fields` | Data | required |
| Label Field | `label_field` | Data |  |

### Insights Hub Outbox

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Operation | `operation` | Select | Time Series Write, Event; required |
| Status | `status` | Select | Queued, Sending, Retry, Unknown, Posted, Failed, Cancelled; read only; default `Queued` |
| Sequence Group | `sequence_group` | Data |  |
| Idempotency Key | `idempotency_key` | Data | required; unique |
| Insights Hub Record | `hub_document` | Data | read only |
| Source Type | `reference_doctype` | Link | → DocType |
| Source | `reference_name` | Dynamic Link | → reference_doctype |
| Attempts | `attempts` | Int | read only; default `0` |
| Next Attempt | `next_attempt_at` | Datetime | read only |
| Last Attempt | `last_attempt_at` | Datetime | read only |
| Posted On | `posted_on` | Datetime | read only |
| Last Error | `last_error` | Small Text | read only |
| Error Details | `error_details` | Code | read only |
| Payload | `payload` | Code | required |
| Sent Payload | `sent_payload` | Code | read only |
| Response | `response` | Code | read only |

### MES Connection

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Adapter | `adapter` | Select | PLEX, FTPC, SAP_DMC, APRISO, AVEVA_MES, CMF_MES, TULIP, FACTORYLOGIX, PASX, PROFICY; required |
| Enabled | `enabled` | Check | default `0` |
| API Documentation | `documentation_url` | Data | read only |
| Base URL | `base_url` | Data |  |
| Site / Plant / Tenant | `site` | Data |  |
| Test Path | `test_path` | Data |  |
| Timeout (seconds) | `timeout` | Int | default `30` |
| CA Bundle Path | `ca_bundle` | Data |  |
| Extra Headers | `extra_headers` | Small Text |  |
| Method | `auth_method` | Select | None, Basic, Bearer Token, API Key Header, OAuth 2.0 Client Credentials; required; default `Basic` |
| Username | `username` | Data |  |
| Password | `password` | Password |  |
| Token | `token` | Password |  |
| API Key | `api_key` | Password |  |
| API Key Header | `api_key_header` | Data |  |
| Token URL | `token_url` | Data |  |
| Client ID | `client_id` | Data |  |
| Client Secret | `client_secret` | Password |  |
| Scope | `scope` | Data |  |
| Entity Mappings | `entity_mappings` | Table | → MES Entity Mapping |
| Pause Outbox | `outbox_paused` | Check | default `0` |
| Notes | `profile_notes` | Small Text | read only |

### MES Entity Mapping (child table)

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Reference Type | `reference_type` | Select | Item, Unit of Measure, Batch, Serial Number, Work Order, Operation, Location, Stock Movement, Job Card, Bill of Materials, Routing, Workstation, Asset; required |
| Path | `path` | Data | required |
| Lookup | `lookup` | Select | Path, Query, OData, JSON Filter; required; default `Query` |
| Key Fields | `key_fields` | Data | required |
| Label Field | `label_field` | Data |  |
| Extra Query | `extra_query` | Data |  |

### MES Outbox

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Connection | `connection` | Link | → MES Connection; required |
| Operation | `operation` | Data | required |
| Status | `status` | Select | Queued, Sending, Retry, Unknown, Posted, Failed, Cancelled; read only; default `Queued` |
| Needs Check | `needs_check` | Check | read only; default `0` |
| Sequence Group | `sequence_group` | Data |  |
| Idempotency Key | `idempotency_key` | Data | required; unique |
| MES Record | `mes_document` | Data | read only |
| Source Type | `reference_doctype` | Link | → DocType |
| Source | `reference_name` | Dynamic Link | → reference_doctype |
| Attempts | `attempts` | Int | read only; default `0` |
| Next Attempt | `next_attempt_at` | Datetime | read only |
| Last Attempt | `last_attempt_at` | Datetime | read only |
| Posted On | `posted_on` | Datetime | read only |
| Last Error | `last_error` | Small Text | read only |
| Error Details | `error_details` | Code | read only |
| Payload | `payload` | Code | required |
| Sent Payload | `sent_payload` | Code | read only |
| Response | `response` | Code | read only |

### S4HANA Entity Mapping (child table)

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Reference Type | `reference_type` | Select | Item, Unit of Measure, Batch, Serial Number, Work Order, Operation, Location, Stock Movement, Asset; required |
| OData Service | `service` | Data | required |
| Entity Set | `entity_set` | Data | required |
| Key Fields | `key_fields` | Data | required |
| Optional Keys | `optional_keys` | Data |  |
| Label Field | `label_field` | Data |  |

### S4HANA Inbound IDoc

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| IDoc Number | `idoc_number` | Data | required; read only |
| Message Type | `message_type` | Data | read only |
| Basic Type | `idoc_type` | Data | read only |
| Sender Partner | `sender` | Data | read only |
| Status | `status` | Select | Received, Processed, Failed; read only; default `Received` |
| External Reference | `external_reference` | Link | → External Reference; read only |
| Error | `error` | Small Text | read only |
| Summary | `summary` | Code | read only |
| Control Record | `control` | Code | read only |
| Segments | `segments` | Code | read only |

### S4HANA Outbox

| Field | Fieldname | Type | Notes |
| --- | --- | --- | --- |
| Operation | `operation` | Select | Production Order Confirmation, Process Order Confirmation, Goods Movement, Confirmation Cancellation, Process Confirmation Cancellation, Material Document Reversal; required |
| Status | `status` | Select | Queued, Sending, Retry, Unknown, Posted, Failed, Cancelled; read only; default `Queued` |
| Sequence Group | `sequence_group` | Data |  |
| Idempotency Key | `idempotency_key` | Data | required; unique |
| S/4HANA Document | `sap_document` | Data | read only |
| External Reference | `external_reference` | Link | → External Reference; read only |
| Source Type | `reference_doctype` | Link | → DocType |
| Source | `reference_name` | Dynamic Link | → reference_doctype |
| Attempts | `attempts` | Int | read only; default `0` |
| Next Attempt | `next_attempt_at` | Datetime | read only |
| Last Attempt | `last_attempt_at` | Datetime | read only |
| Posted On | `posted_on` | Datetime | read only |
| Last Error | `last_error` | Small Text | read only |
| Error Details | `error_details` | Code | read only |
| Payload | `payload` | Code | required |
| Sent Payload | `sent_payload` | Code | read only |
| Response | `response` | Code | read only |
