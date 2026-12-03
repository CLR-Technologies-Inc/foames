# Deviations, concessions and CAPA

FoaMES keeps one register of departures from approved requirements, so they can be reviewed, aged
and trended in one place instead of being found one validation result, punch item or batch note at a
time. It has three records:

| Record | What it is | Closed or approved by |
| --- | --- | --- |
| **Deviation** | A departure found after it happened: from a protocol criterion, a procedure, a specification, a validated state | Someone who neither raised nor investigated it |
| **Concession** | A planned deviation (a waiver): approved before the departure, bounded by a scope, two dates and optionally a quantity | FoaMES Quality, never the requester (submitting is the approval) |
| **CAPA** | A corrective or preventive action that removes the cause | Closed only after someone other than its owner checks that it worked |

This is ordinary quality-system practice, described in ISO 9001 (clauses 8.7, nonconforming
outputs, and 10.2, nonconformity and corrective action), ICH Q10 section 3.2.2 (the CAPA system),
21 CFR 211.192 and 820.100, and EU GMP Chapter 1 and Annex 15 section 3. FoaMES gives you the records
and the rules between them; your quality system decides the classifications, the due dates and who
signs.

## Deviations

Anyone with a FoaMES role can raise a Deviation. Give it a title, a **Classification**, a
**Category**, when it was discovered and what happened, and say where: a **Machine**, a **Process**,
and the record it was found on (**Source Type** and **Source**: a Validation Execution, Commissioning
Test, Punch Item, Standard Operating Procedure, Work Instruction Run, Safety Incident or any other
record).

| Classification | Meaning | Due by default | Needs |
| --- | --- | --- | --- |
| Minor | No impact on quality, safety or compliance expected | 30 days after discovery | Impact assessment, disposition |
| Major | Possible impact | 30 days | As Minor, plus a root cause and a CAPA, or a written reason why no CAPA is needed |
| Critical | Likely impact on product quality, safety or data integrity | 15 days | As Major |

Set **Due On** to override the default. The **Overdue** flag is kept current every day.

The status moves Open, Under Investigation, Pending Approval, Closed (or Cancelled). A deviation is
closed only from Pending Approval, and only when:

- it has a description, an impact assessment and a **Disposition** (*Accept: no impact*, *Accept
  with conditions* with the conditions written down, *Rework or repeat*, *Reject*);
- a Major or Critical one has its root cause and a CAPA or a reason for none;
- the person closing it is not the one who raised it or the investigator.

**Open Items** on the form lists what still stops closure. A closed or cancelled deviation cannot be
reopened; raise a new one and link the old one in its description. **Create CAPA** opens a draft CAPA
linked to the deviation.

### From validation executions

When a [Validation Execution](validation.md) is approved, every failed result with a deviation
written up becomes a Deviation in the register, with category Validation, the execution as its
source, the result row number, the criterion as the requirement, and the result's deviation and
impact assessment. A critical criterion starts as Critical, a rejected deviation as Major and an
accepted one as Minor. An accepted Minor deviation starts at Pending Approval, since the execution's
reviewer has already seen it; the others start Open. The result row links to it in **Deviation
Record**. The execution's own outcome is unchanged.

## Concessions

A Concession states what it covers (**Scope**), the **Requirement Departed From**, what is done
instead, the justification and risk assessment (with a reference to an Enterprise Risk, PFMEA or
Hazard Assessment if one covers it), **Valid From** and **Valid Until**, and, with **Limit by
Quantity**, a **Quantity Limit** and unit.

Submitting approves it. Approval needs every field above, an end date not before the start, a
positive quantity limit when one is set, and an approver who is not the requester. Its status then
follows the calendar and its use: Scheduled before its start, Active, Expired after its end, Exhausted
when its quantity is used up, Withdrawn when someone with approval rights ends it early.

**Record Use** adds a quantity used under the concession. It is refused when the concession is not
Active or the quantity would take it over its limit: that use is not covered and needs a Deviation,
which can name the concession it went beyond.

## CAPA

A CAPA has a type (corrective, preventive or both), an **Owner**, a **Due On** date, the problem, the
root cause and an action plan. Its status follows its fields:

| Status | When |
| --- | --- |
| Open | Created |
| In Progress | Action taken recorded, or an effectiveness check found it Not Effective |
| Implemented | Implemented On set (with the action taken) |
| Closed | An effectiveness check found it Effective |
| Cancelled | Set by hand |

The effectiveness check is due on **Effectiveness Check Due**, by default 90 days after
implementation. It records the result, the evidence and who checked; the owner cannot check their own
CAPA. After a Not Effective check, record the further action, then clear the result and set a new
implementation date. A closed or cancelled CAPA cannot be reopened.

## Review and suggestions

The **Deviation Review** report (FoaMES Quality workspace, Deviations card) lists open deviations
overdue first, then by classification and age, with what each happened to, where it was found, its
CAPA and concession, and a chart of open deviations by age and classification. Filter by status,
classification, category or machine, or include closed ones.

`foames.foames_validation.deviation_api.get_deviation_summary(machine=None)` returns the counts a
review board starts from: open by classification, status and age, overdue, closed in the last 30
days with the median days to close, recurring subjects, active concessions and open CAPAs. It counts
only records the caller may read.

Once a day `foames.foames_validation.tasks.check_deviations` moves concessions between their
statuses, refreshes the Overdue flags and raises Agent Suggestions (category Quality) for:

| Rule key | Severity | When |
| --- | --- | --- |
| `deviation:overdue:<name>` | Critical for a Critical deviation, else Warning | Past its due date and not closed |
| `deviation:recurring:<subject>:<category>` | Warning | Three or more deviations of one category on one machine, process or source in 90 days |
| `concession:expiring:<name>` | Info | An active concession ends within 7 days |
| `concession:exhausted:<name>` | Warning | Its quantity is used up |
| `concession:expired:<name>` | Warning | It expired but is still marked In Use |
| `capa:overdue:<name>` | Warning | Past its due date and not implemented |
| `capa:effectiveness:<name>` | Info | Implemented and its effectiveness check is due |

## Code

| Module | Holds |
| --- | --- |
| `foames/foames_validation/deviations.py` | The rules, with no Frappe dependency: classifications, due dates, status transitions, closure checks, concession status and use, CAPA status and effectiveness, recurrence, the summary, the findings |
| `foames/foames_validation/doctype/deviation/`, `concession/`, `capa/` | The DocTypes |
| `foames/foames_validation/deviation_api.py` | The reads and `get_deviation_summary` |
| `foames/foames_validation/report/deviation_review/` | The Deviation Review report |
| `foames/foames_validation/tasks.py` | `check_deviations`, the daily check |
