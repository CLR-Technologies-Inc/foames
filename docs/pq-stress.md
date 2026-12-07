# PQ load, stress and soak testing

A performance qualification of the MES itself asks whether FoaMES keeps up with the load it will
carry: machine events arriving from every line at peak, people using the desk at the same time, and
queues that drain rather than grow, both at peak and over a long run. The harness drives a test or
staging site with that load, measures it, and stores the result as an
[Implicit Validation Run](implicit-validation.md), so a PQ execution cites hashed evidence by its ID
instead of a screenshot.

**Run it against a test or staging site, never production.** With `--ingest` it writes Machine
Events for one probe machine. The runner refuses a URL whose host you have not typed again in
`--confirm-host`, plain HTTP to anything but localhost, and the Production environment.

## What it measures

| Load | How | Measured |
| --- | --- | --- |
| Machine-event ingest | Signed `ingest_machine_events` posts (HMAC, as a gateway sends them) for the probe machine, at a scheduled rate that does not slow down when the server does (open loop) | Latency per request, accepted events per second, errors |
| Users | Concurrent read users, each calling read endpoints in turn with a think time (by default the Machine Event count, the Machine list and the qualification status; add your own with `--read-path`) | Latency per request, errors |
| Queues | Every `--observe-every` seconds, the number of outbox rows waiting (Queued, Sending, Retry, Unknown) in the MES, ERPNext and Insights Hub outboxes that are installed | Backlog |
| Ingest to visible | With `--ingest`, a probe event each observation, then a poll until it can be read back | Lag in ms |

The samples are grouped into windows (at least 25 per run, 1 to 60 s each). Each window has its
ingest rate, ingest and read p95 latency, error rate, highest backlog and visibility lag.

## Profiles

`--base-rate` is the expected peak ingest in events per second: the sum over the machines and
gateways the site will serve.

| Profile | Duration | Ramp | Read users | Ingest after the ramp | Use |
| --- | --- | --- | --- | --- | --- |
| smoke | 150 s | 30 s | 2 | the base rate | Check the set-up |
| load | 15 min | 2 min | 10 | the base rate | The expected peak, held |
| stress | 20 min | 2 min | 20 | 1, 1.5, 2 and 3 times the base rate, in equal steps | Find where the limits are first crossed (`first_breach` in the result) |
| soak | 8 h | 5 min | 10 | the base rate | Stability over a shift: leaks, growing queues, drifting latency |

`--duration`, `--ramp` and `--users` override a profile.

## Acceptance

The run is judged by an Implicit Validation definition the harness writes from the profile. Every
check is statistical, over the windows:

| Check | Criterion | Default | Blocking |
| --- | --- | --- | --- |
| ingest-latency | Ingest p95 in every window at most | 1000 ms | yes |
| read-latency | Read p95 in every window at most | 2000 ms | yes |
| error-rate | Errors in every window at most | 1 % | yes (Critical) |
| ingest-throughput | Load and soak: accepted ingest in each whole window after the ramp at least `min_throughput_ratio` of the offered rate | 0.95 | yes |
| ingest-latency-stable | Soak: ingest p95 in statistical control (Western Electric rules) over the run | | yes |
| queue-backlog | Highest outbox backlog at most | 500 | no, a warning |
| visibility-lag | Ingest-to-visible lag at most | 5000 ms | no, a warning |

Set your own limits from the user requirements with `--limits`, for example
`--limits '{"ingest_p95_ms": 500, "error_rate_pct": 0.1}'`. The limits are part of the stored
definition, so the evidence shows what was asked as well as what was measured.

A stress run steps past the peak on purpose and is expected to fail its limits at some step; it is
read for where that happens, not cited as a pass. Over a long soak the control rules can signal on
ordinary noise: read the signals before calling it drift.

## Running it

On the [dev bench](dev-bench.md):

```bash
cd docker
./bench.sh up
./bench.sh bench execute foames.foames_validation.pq_stress_setup.prepare --kwargs '{"out": "/tmp/pq.json"}'
docker compose exec -T bench cat /tmp/pq.json   # FOAMES_API_KEY, FOAMES_API_SECRET, FOAMES_WEBHOOK_SECRET
./bench.sh serve &
cd ..
export FOAMES_API_KEY=... FOAMES_API_SECRET=... FOAMES_WEBHOOK_SECRET=...
python -m foames.foames_validation.pq_stress --site http://localhost:8000 --confirm-host localhost \
    --profile smoke --base-rate 5 --ingest --post-run --revision my-change-1
```

`pq_stress_setup.prepare` creates the probe machine (source id `pq-stress-probe`), sets a new webhook
secret and makes API keys, and writes them to a file; it refuses a site without `allow_tests`. On a
staging site, make the probe machine, the webhook secret and an API user yourself: the user needs read
access, and for `--post-run` a role that may start an implicit validation.

In GitHub Actions, the **PQ stress run** workflow (manual dispatch only) does the same on a throwaway
bench in the runner and keeps the result JSON as an artifact. The bench, and the run stored on it, is
deleted at the end, so a PQ on a real site repeats the run on its own staging site.

The runner needs only the Python standard library and the `foames` source tree (it imports
`foames.foames_mes.signing`, `foames.foames_validation.pq_load` and `foames.foames_validation.implicit`, none of which needs Frappe).

## The result

`--out` (default `pq-stress-result.json`; a `.json` file name, written in the working directory) holds the profile, the overall summary (offered and
accepted events, p50/p95/p99 and maximum latency, errors, backlog, visibility lag), `first_breach`,
every window, the definition and the dataset. The runner evaluates the dataset against the definition
locally on every run and records `local_outcome` and `local_checks` (each check's outcome). With
`--post-run` the file also holds the Implicit Validation Run's name, and `outcome` is the one the site
stored; without it, `outcome` is the local one. The runner exits 0 only when `outcome` is Pass, and 1
for Fail, Indeterminate or a run the site did not store, so scripts and CI see a missed limit. A run
without `--ingest` states only the read, error-rate and backlog checks, so it is judged on what it
measured. A stress
run steps past the expected peak on purpose and usually exits 1; read `first_breach` for where the
limits were crossed.

## Citing it in a PQ

Give the PQ protocol a Pass/Fail criterion such as "The MES meets its performance requirements under
the load profile". In the execution, put the Implicit Validation Run's ID in the result's evidence
notes and record Pass only when the run passed. A gate in code can check the run instead of taking
anyone's word for it:

```python
from foames.foames_validation.implicit_api import require_passed

require_passed(run_id, configuration_revision, environments=("Integration", "Production Candidate"))
```

The harness posts a supplied dataset, which an implicit validation never accepts for the Production
environment: load test evidence comes from a test or staging site by design.

## Code

| Module | Holds |
| --- | --- |
| `foames/foames_validation/pq_load.py` | Pure: profiles and the rate schedule, windows, percentiles, summary, the dataset and the definition |
| `foames/foames_validation/pq_stress.py` | The runner: standard library only, no Frappe |
| `foames/foames_validation/pq_stress_setup.py` | Prepares a bench test site |
| `.github/workflows/pq-stress.yml` | The manual Actions run on a throwaway bench |
