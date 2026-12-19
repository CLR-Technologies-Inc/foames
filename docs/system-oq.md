# Qualifying FoaMES as a computerized system

An MES is itself a computerized system that a regulated or quality-managed site qualifies before
relying on it. Its operational qualification (OQ) shows that the interfaces carry the right data,
that only the right people can do the right things, that accounts made for testing are gone before
go-live, and that the security configuration matches the site's policy. FoaMES keeps the records
and runs the checks for each of these; your validation plan decides which apply and who approves.

This follows published practice: GAMP 5 (second edition), 21 CFR Part 11 (11.10(d), (e), (g) and
11.300), EU GMP Annex 11 (sections 5, 7 and 12), PIC/S PI 011, and IEC 62443-3-3 for the security
requirements. FoaMES does not make a site compliant by itself.

Protocols for this OQ are ordinary [Validation Protocols](validation.md). Where the protocol must
name the system itself rather than a machine, that is what the validation module's subject types
are for.

## Interface flows

An **Interface Flow** is one flow of data into, out of or through FoaMES: its ID and title, the
source and target systems, the mechanism (signed webhook, MQTT, Sparkplug B, OPC UA, BACnet/IP,
Modbus TCP, a historian bridge, an adapter outbox, REST, MCP, file transfer, manual entry), what
triggers it, the data it carries and the **Test Method** the OQ uses to show it carries the right
data (a known record sent and compared at the other end, a bad one rejected, the behaviour when the
link drops). A flow that writes to another system names the **Connector Key** its writes pass the
[read-only gate](read-only-mode.md) under, and it can link the OQ protocol that tests it. Mark
**Critical** the flows whose data decides quality, release or a regulated record.

**Record Check** adds a dated Pass or Fail with notes and evidence. The flow's status follows:

| Status | When |
| --- | --- |
| Not Verified | No check yet |
| Verified | The latest check passed, within **Re-verify Every** days (365 by default; 0 means only after a change) and not before **Last Changed** |
| Verification Due | The latest passing check is older than the interval, or the flow changed since |
| Failed | The latest check failed |
| Retired | The flow is no longer used |

## Access review

An **Access Review** is a periodic review of every account's roles. **Load Accounts** lists the
FoaMES users and administrators (or every system user) with their roles, last login and whether they
hold an API key, and flags what a reviewer should look at:

| Flag | Meaning |
| --- | --- |
| Dormant | No login for more than **Dormant After** days (90 by default) |
| Never Logged In | Enabled for longer than that and never used |
| Privileged | Holds System Manager or FoaMES Policy Administrator |
| Possibly Shared | The account name looks generic (admin, test, shared, operator, ...) |
| No Roles | Enabled with no role |
| Test Account | A registered test account that is still enabled |
| Disabled With API Key | A disabled user that still holds an API key |
| Reviewer's Own Account | The reviewer's own account, which another reviewer decides on |

Each flagged account needs a decision (Keep, Change Roles, Disable), and keeping a flagged account
needs a reason. Submitting completes the review; the person who submits it is its reviewer and may
not decide on their own account. FoaMES changes no account: people carry out the decisions.

## Test accounts

A **Test Account** registers a user made for qualification testing: its purpose, the protocol it
serves and an expiry date. **Disable User** disables the user and records who did it and when. A
test account still enabled after its expiry is a Critical suggestion every day until it is dealt
with, and the security checks fail while any test account is enabled.

## Role permission matrix

The **Role Permission Matrix** report lists every permission rule on the FoaMES DocTypes, standard
or customised (a DocType with customised rules shows only those, since Frappe uses them instead):
the role, the permission level, whether it applies only to the owner and the rights it grants. Export
it as the evidence an OQ compares with the approved matrix. `get_role_matrix` returns the same rows.

## Security checks

The **System Security Checks** report reads the site's configuration and judges it:

| Check | Reference | Fails or warns when |
| --- | --- | --- |
| Password strength policy | IEC 62443-3-3 SR 1.7, Part 11.300 | The policy is off or its minimum score is below 2 |
| Two-factor authentication | SR 1.1 RE 2 | Off (warning) |
| Idle sessions end | SR 2.6 | Session expiry above 12 hours (warning) |
| Failed logins limited | SR 1.11 | No limit, or no lockout time |
| HTTPS | SR 3.1, SR 4.1 | The site URL is not https |
| Scoped telemetry webhooks | SR 3.1 | No enabled telemetry collector credential (warning) |
| Writes wait for sign-off | SR 5.2, read-only mode | Read-only mode is off and some connector writes without sign-off (warning) |
| Requester cannot sign off | Part 11.10(g), Annex 11 section 12 | Second-person sign-off is off |
| Few administrators | SR 2.1 | More than three users with System Manager (warning) |
| Administrator not used day to day | SR 1.1 | The built-in Administrator has logged in (warning) |
| No dormant accounts | SR 1.3 | Any dormant or never-used account (warning) |
| No test accounts enabled | GAMP 5, Annex 11 section 12 | Any registered test account is enabled |
| Disabled users hold no API key | SR 1.5 | Any (warning) |
| Policy administrators do not sign writes | FoaMES authorization | A policy administrator also holds a sign-off role (warning) |

A setting that cannot be read shows Not Checked. `run_security_checks` returns the same rows.
`get_security_oq_criteria` returns ten Pass/Fail acceptance criteria for an OQ of the system's
security (personal accounts, the role matrix, denied actions, lockout, session end, audit trail,
second-person sign-off, backup and restore, this report, test accounts disabled) to copy into a
protocol.

## Suggestions

Once a day `foames.foames_validation.tasks.check_system_oq` refreshes the flows' and test accounts'
statuses and raises Agent Suggestions (category Quality):

| Rule key | Severity | When |
| --- | --- | --- |
| `system-oq:flow:<flow>` | Warning | A flow failed its latest check or is due for verification |
| `system-oq:test-account:<user>` | Critical | A test account is enabled past its expiry, or with none |
| `system-oq:access-review` | Warning | No access review completed in the last 180 days |

## Code

| Module | Holds |
| --- | --- |
| `foames/foames_validation/system_oq.py` | The rules, with no Frappe dependency: flow status and definition, access flags and review decisions, test accounts, the security checks, the findings, the security OQ criteria |
| `foames/foames_validation/system_oq_api.py` | The site reads: accounts, the role matrix, the site facts, `run_security_checks`, the daily check |
| `foames/foames_validation/doctype/interface_flow/`, `access_review/`, `test_account/` | The DocTypes |
| `foames/foames_validation/report/role_permission_matrix/`, `system_security_checks/` | The reports |
