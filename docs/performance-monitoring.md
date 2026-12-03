# Performance monitoring periods

A qualification shows that equipment or a process can perform. A **monitoring period** shows that it
does, in routine use, over a planned window after qualification: a stated number of samples is taken
and judged before the equipment or process is relied on without extra checks. FoaMES records the
plan, counts the samples, judges them against the plan every day and keeps the reviewed conclusion
as a submitted record.

A monitoring period sits beside the qualification records in [validation.md](validation.md). It
usually follows a PQ or PPQ, and it can be cited from the protocol it follows.

## The record

**Monitoring Period** (submittable, numbered `MP-.YYYY.-`) holds:

| Section | Fields |
| --- | --- |
| Subject | Title, the Validation Protocol it follows, the Machine or the Process name, the owner, start and end dates |
| Sampling plan | The basis, its inputs, the acceptance number, the computed sample target and a rationale |
| Samples | Where the samples come from: entered by hand (**Monitoring Sample** rows: a date, how many were sampled, how many failed, a reference and a note) or counted from machine data (a Measurement on the Machine, judged against lower and upper limits), and an optional minimum Ppk |
| Progress | Samples taken, failures, progress against the target, the capability over the window, open items, when it was last evaluated |
| Conclusion | The written conclusion, who reviewed it and the outcome |

## Sampling bases

The sample target comes from one of four published bases. Pick the one your quality system already
uses and record why in **Basis Rationale**.

| Basis | Inputs | Sample target |
| --- | --- | --- |
| **Fixed Count** | Sample Count | The stated number, for example from the protocol |
| **ISO 2859-1** | Lot Size, Inspection Level (general I, II, III or special S-1 to S-4) | The single-sampling, normal-inspection sample size for the lot size's code letter (ISO 2859-1 Tables 1 and 2-A), never more than the lot |
| **Success Run** | Reliability R, Confidence C | n = ln(1 - C) / ln(R), rounded up: the zero-failure sample size that demonstrates R with confidence C (for example 59 for 95 % reliability at 95 % confidence) |
| **Duration** | Start and end only | No count: the period is judged when the window ends, on what the window produced |

The **acceptance number** is the number of failures the plan allows. For ISO 2859-1, read it from the
standard's master table for the AQL you chose and enter it with the plan; FoaMES does not hold the
AQL table. For a success run it is 0.

## How a period is judged

The daily check re-evaluates every open period:

| Status | When |
| --- | --- |
| Planned | Before the start date |
| In Progress | Inside the window and short of the target |
| Target Met | The target is reached, failures do not exceed the acceptance number and, when a minimum Ppk is set, the measurement's Ppk over the window reaches it |
| Failed | Failures exceed the acceptance number, or the capability minimum is not reached once the target is met and the window has ended |
| Ended Short | The window ended before the target was reached |

With machine data, a sample is a reading of the Measurement in the window, and a failure is a reading
outside the limits. The capability is Ppk from `spc.capability` over the window's readings (at least
two are needed). The Ppk minimum applies only to machine data; hand-entered samples are judged by
their failures alone.

## Closing a period

A period is submitted once it is Target Met, Failed or Ended Short. Submitting records the reviewer
and the outcome, and it needs a written conclusion. The owner of a period cannot review it. A failed
period is a reason to raise a deviation; an ended-short period can be amended with a longer window
and a reason, or closed as not demonstrated.

## Suggestions

`foames.foames_validation.tasks.check_monitoring_periods` runs daily and raises an **Agent
Suggestion** (category Quality) with rule key `monitoring:<status>:<period>`:

- Failed: severity Critical;
- Ended Short: Warning;
- Target Met: Info, asking for the review.

## Roles

FoaMES Quality creates, submits, cancels and amends periods. Engineers and Supervisors create and
edit them. Operators read them.

## Code

| Module | Holds |
| --- | --- |
| `foames/foames_validation/monitoring.py` | The rules, with no Frappe dependency: ISO 2859-1 code letters and sample sizes, the success-run sample size, the sample target, evaluation and findings |
| `foames/foames_validation/doctype/monitoring_period/` | Monitoring Period (+ Monitoring Sample) and `refresh_open_periods` |
| `foames/foames_validation/tasks.py` | `check_monitoring_periods`, the daily check |
