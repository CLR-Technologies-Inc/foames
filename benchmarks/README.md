# FoaMES agent benchmark

A small, reproducible benchmark of how well coding agents use and develop FoaMES. Every agent gets the same task, on the same commit, in a clean copy of the repository. Hidden tests check the result against FoaMES's manufacturing invariants, and each run records its time, tokens and cost. The benchmark then suggests which kind of model to start with for a project's technology readiness level (TRL) and process complexity.

It is written for senior design teams, master's students and PhD researchers who build on FoaMES and want evidence, not opinions, about which agent to trust with which part of the work.

- **Standard library only.** Python 3.10 or later. No Frappe site and no database for the pure-Python tasks.
- **Sandboxed.** Agents run where they can see their workspace and nothing of the benchmark: in a Docker container, or on Linux in a private mount namespace. See [Sandbox](#sandbox).
- **Any agent.** Claude Code, Codex CLI, Gemini CLI, OpenCode, Aider, or your own script. An agent is a command line in [agents.json](agents.json).
- **Runs under Inspect AI and Hawk.** The same tasks run as the Inspect task `foames_bench/foames_bench`, and as YAML eval sets with METR's [Hawk](https://hawk.metr.org), locally or in GitHub Actions at no cost. See [docs/hawk.md](docs/hawk.md).
- **Outside the app.** Nothing here is imported by the `foames` app. The Benchmark checks workflow runs offline harness tests, reference/no-op controls and synthetic data checks on Linux and Windows; model runs remain explicit operator actions.

## AI task suite

[ai-tasks/](ai-tasks/README.md) holds a separate, vendor-neutral benchmark of AI models on 52
manufacturing task types (text, documents, images, video, 3D, audio, tables, forecasting,
simulation and graphs), with synthetic datasets, scorers, trivial baselines and one adapter
interface for any model. It shares no code with the agent benchmark below and runs on the
standard library alone: `cd ai-tasks && python -m foames_ai_tasks validate`.

## Agent stacks side by side

[agent-stacks/](agent-stacks/README.md) asks the same questions about the coffee demo's records of
each AI vendor's own API (Google Gemini, Cohere, OpenAI, IBM watsonx.ai, Anthropic, Mistral, NVIDIA,
OpenRouter, and open-weight models on Ollama), through the same FoaMES MCP tools, and writes one
page that shows the answers side by side with checks against the site's own values:
`cd agent-stacks && python -m foames_agent_stacks validate`.

## Install

```bash
git clone https://github.com/CLR-Technologies-Inc/foames.git
cd foames/benchmarks
python -m foames_bench validate        # works without installing anything
pip install -e .                       # optional: adds the `foames-bench` command
pip install -e ".[inspect]"            # optional: the Inspect AI front end
pip install -e ".[hawk]"               # optional: METR's Hawk for eval sets (Python 3.13+)
```

The editable install matters: the tasks live next to the package, not inside it. To benchmark another FoaMES checkout, such as your own fork, pass `--repo /path/to/foames` or set `FOAMES_REPO`.

## Quick start

```bash
foames-bench list                       # the tasks
foames-bench validate                   # reference solutions pass, a no-op fails: the grader works
docker build -t foames-bench-agent sandbox
foames-bench agents                     # which agent CLIs and sandboxes are available here
foames-bench estimate --agents 4 --tasks 6 --reps 2 --per-run 1.00
foames-bench run --agents codex-frontier --reps 2 --cap-usd 25
foames-bench report runs/<run id>
foames-bench recommend --trl 5 --complexity medium --results runs/<run id>
foames-bench recommend --trl 5 --complexity medium --ecl 3   # raise the tier to the machine's ECL
foames-bench matrix                     # the TRL x complexity table, then the ECL table
foames-bench replay verify --out runs/replay  # offline machine-data faults against golden expectations
```

The [offline fault replay](docs/fault-replay.md) checks resets, rollover, late/repeated readings,
heartbeat gaps, recovery and signed-message validation without a site or network connection.
It produces JSON/Markdown evidence and a failing exit code for a violated expectation; its
in-memory arrival/watchdog model is explicitly separate from Frappe integration tests.

To run an agent by hand, or from another harness, make a workspace and grade it afterwards:

```bash
foames-bench prepare --task oee-unknown-time --dest /tmp/ws    # writes /tmp/oee-unknown-time.prompt.md too
# ... run your agent in /tmp/ws with that prompt ...
foames-bench grade --task oee-unknown-time --workspace /tmp/ws --seconds 412 --cost-usd 0.38
```

`prepare` and `run` build each workspace from committed `HEAD`; ignored, untracked and dirty tracked files in the checkout are not agent inputs. Preparation also stops if the committed tree or task setup produces a secret-like path or private-key file. Commit the intended source changes before benchmarking them.

The commands clear and refill a destination only when it is new, empty, or a workspace foames-bench prepared before (marked by `.foames-bench/workspace-owner`). Any other directory with files in it is left untouched and the command stops, so pointing `--dest` at the wrong folder costs nothing. The marker is written before any copy starts, so an interrupted `prepare` can simply be run again.

## Sandbox

`foames-bench run` puts every command agent, and every test that imports its code, in a sandbox. The configurations in `agents.json` switch the agents' permission prompts off so they can work unattended (`--dangerously-skip-permissions`, `--full-auto`, `--yolo`, `--yes-always`), so the sandbox is what stops an agent from reading the hidden tests and the reference solutions, or from touching the rest of your machine.

| `--sandbox` | What the agent sees | Needs |
| --- | --- | --- |
| `docker` | Only its workspace, at `/workspace`, in a container built from [sandbox/Dockerfile](sandbox/Dockerfile). Runs as your user. Network `bridge` by default (`--sandbox-network none` for local models on a socket you mount, or a custom network). | Docker on Linux, macOS or Windows, and the image: `docker build -t foames-bench-agent sandbox` (pinned to a reviewed `PYTHON_DIGEST`) |
| `unshare` | Your machine, except that the FoaMES checkout is replaced by an empty filesystem with only the prepared workspace mounted back, and the agent has its own process namespace. Your home directory and network stay, so CLI logins work. | Linux with unprivileged user namespaces and util-linux `unshare` |
| `auto` (default) | `docker` when the daemon answers and the image exists, else `unshare`, else the run stops and says what to do. It never falls back to no sandbox. | |
| `none` | Everything. Only for trying an agent out: the run is recorded as `none` and the report says not to publish it. | |

Docker is the one to use for results you publish. The Dockerfile pins `python:3.12-slim` to a reviewed `sha256:...` manifest digest (`PYTHON_DIGEST`), so every build starts from the same base; pass `--build-arg PYTHON_DIGEST=sha256:...` with another reviewed digest to move it. In the container an agent receives proxy and local-model settings from `DEFAULT_PASSTHROUGH` ([sandbox.py](foames_bench/sandbox.py)); provider credentials are passed only when that agent lists the variable. An agent CLI must be in the image (`foames-bench agents` and `run` check).

The bundled npm manifest and lock install Codex CLI 0.172.0. Both the direct package and its platform packages have exact versions, HTTPS archive URLs and committed SHA-512 integrity values. To choose other npm agents, put a reviewed npm v3 `package.json` and `package-lock.json` in the sandbox build context, pin every direct dependency to an exact version, and select them with `NPM_AGENT_PACKAGE_JSON` and `NPM_AGENT_PACKAGE_LOCK`. The image validates every locked package before `npm ci`; the legacy `NPM_AGENTS` override is rejected. Python requirements must likewise pin every direct and transitive dependency using `==` and include its wheel hashes; the image enforces `--require-hashes` and `--only-binary :all:`. Put that lockfile in the sandbox build context and select it with `PIP_AGENT_REQUIREMENTS`. The legacy `PIP_AGENTS` override is rejected. Record the resulting image digest with published results. Per-agent options go in `agents.json`:

```json
"sandbox": {"env": ["MY_PROVIDER_KEY"], "mounts": ["~/.config/opencode:/tmp/.config/opencode:rw"], "network": "host"}
```

An agent that logs in through a browser rather than an API key needs its login folder mounted (`:rw`, since the CLI refreshes tokens), or use `unshare`. A model served by Ollama on the host is at `http://host.docker.internal:11434` from the container on macOS and Windows; on Linux use `"network": "host"`.

Isolation is one of two defences. The runner also hashes the task folder, the harness and the pristine regression tests before and after each run, and fails a run that changed them. Do not run agents on a machine whose files matter even so, and check each agent command against your installed version once before a paid run, because the CLIs change their flags.

## The tasks

| Task | Complexity | What the agent must do | How it is scored |
| --- | --- | --- | --- |
| `counter-reset` | low | Find why a PLC restart added 4,800 phantom parts and fix it | Exact counts; the counter invariants (first reading, reset, out-of-order, rollover) as property tests |
| `oee-unknown-time` | medium | Build an OEE time ledger from a state timeline with network gaps | Minute-by-minute ledger values; unknown time stays loss; every minute is accounted once |
| `spc-ewma-chart` | medium | Add an EWMA chart for small drifts | Values against an independent computation; detection of a 1-sigma shift; a bound on false alarms; purity |
| `process-mining-analysis` | medium | Answer a production engineer's questions about a welding cell's event log | Variants, cycle time, rework, bottleneck and open orders; the answers must regenerate from the script and follow the data |
| `erp-retry-after` | high | Honour S/4HANA throttling, and find why a confirmation was posted twice | Retry-After parsing and backoff; no duplicate posting after a 504; idempotency rules intact |
| `process-spec-network-loss` | high | Turn an incomplete plant request into a specification with executable acceptance criteria | A written rubric; the acceptance tests must pass now and must catch three planted regressions |

### Sector case studies

A second suite, `sector-case-study`, has 43 tasks: one per major industrial sector (the NAICS manufacturing subsectors, plus oil and gas, mining, utilities, and data centers, healthcare, higher education, commercial real estate, warehousing and trucking), each built on an improvement reported in a public US government document or record from DOE, EPA or NIST MEP. The agent measures a week before and a week after the change from FoaMES machine events, checks the document's claim against the measurement, and writes the case study up. All of them share one specification and one grader, so results compare across sectors. Run them with `--suite sector-case-study`; `run` without `--suite` or `--tasks` runs only the six tasks above. The sectors, sources and scoring are in [docs/sector-case-studies.md](docs/sector-case-studies.md).

### Manufacturing-data validation

A separate, deterministic track checks FoaMES itself rather than an agent. `foames-bench data` replays public manufacturing datasets through FoaMES's counter, OEE ledger, SPC and process-mining code, and compares each result with a value computed independently from the raw rows. The datasets are CNC changeovers, a beverage bottling line, SECOM semiconductor quality, and a [CNC equipment study](docs/cnc-equipment-study.md) of a CNC lathe and a fleet of three CNC mills that also checks the ECL profile an equipment agent gets for each machine. Datasets are downloaded into a local cache with their license and checksums checked, never vendored. `--synthetic` runs offline on invented data in the same shapes. See [docs/manufacturing-data.md](docs/manufacturing-data.md).

The tasks use only public FoaMES code and invented data. Each one lives in [tasks/](tasks/) with its prompt, an optional setup that plants the defect, hidden tests, and a reference solution. Hidden tests and reference solutions are never copied into the agent's workspace, the [sandbox](#sandbox) keeps the agent from reading them elsewhere, and a run that edits them fails. They are public in this repository, though, so a model trained on it may have seen them; see [docs/methodology.md](docs/methodology.md#contamination).

## Scoring

| Dimension | Weight | Measured by |
| --- | --- | --- |
| Engineering correctness | 40 % | Hidden functional tests (75 %), the repository's own tests taken from the pristine checkout (25 %) |
| Process-development quality | 35 % | Hidden invariant tests, tests the agent wrote, staying in scope, notes on assumptions; a rubric for the specification task |
| Delivery efficiency | 25 % | Cost and wall time against the task's budget |

A run **succeeds** only when correctness reaches 0.8 and every invariant test passes, because a change that breaks a FoaMES invariant is not merged. Efficiency is paid only on success, so a cheap wrong answer never outranks a correct one. Rankings use **quality** (correctness and process, without cost), and cost per success is reported next to it. Details are in [docs/methodology.md](docs/methodology.md).

Each run records the pass rate with a 95 % interval, first-attempt success, reproducibility across repetitions, regressions, wall time, tokens, dollars and where the dollar figure came from (reported by the agent, estimated from token prices, or local). Every patch, prompt and agent transcript is kept in the run directory.

## Which model for which project

[docs/model-matrix.md](docs/model-matrix.md) gives a starting recommendation for each TRL band (1-3, 4-6, 7-9) and process complexity (low, medium, high): open-weight models, low-cost hosted "baseline" models, or frontier models. It says which benchmark tasks a model must pass to qualify for that cell. **The matrix is dated (2026-11-04) and has not yet been backed by real agent runs.** Run the qualifying tasks with your own agents and `foames-bench recommend --results` ranks them for your cell. Add `--ecl` for the Equipment Complexity Level (1 to 5) of the machine involved: it raises the tier to the ECL's minimum, marks ECL 4 "Human Expert Recommended" (one expert), and marks ECL 5 "Expert Team Required" (a distributed team of experts). At ECL 5 no tier is adequate yet, so no agent qualifies.

## Pilot budget

Four agents, six tasks and two repetitions are 48 runs. At an assumed $1 a run that is $48. That figure is an assumption, not a provider price. The task budgets in `task.json` add up to $7.50 per agent per repetition, and they are scoring references, not limits. Use `--cap-usd` to stop starting new runs once the spend you can see reaches a cap. Open-weight models on your own hardware cost electricity and time, which are not tracked. Start with the pure tasks. Frappe integration tasks will cost more.

## Layout

```
benchmarks/
  agents.json              agent command lines, usage parsers, prices, sandbox options
  sandbox/Dockerfile       the image agents run in with --sandbox docker
  sandbox/compose.yaml     the same image as an Inspect AI Docker sandbox
  hawk/                    Hawk eval sets: a zero-cost smoke run and free-tier models
  foames_bench/            the harness (cli, runner, workspace, sandbox, agents, grading, scoring, usage, report, recommend, mfgdata)
    stubs/frappe/          a stand-in so FoaMES's pure modules import without a bench
    inspect_eval.py        Inspect AI task foames_bench/foames_bench (also run by Hawk)
    transfer.py            moves the workspace into an Inspect sandbox and the agent's tree back
  tasks/<id>/              task.json, prompt.md, setup.py, reference.py, hidden/
  tasks/_<family>/         what a family of tasks shares (the sector case studies)
  data/recommendations.json  the TRL x complexity matrix
  datasets/manifest.json   public manufacturing datasets for `foames-bench data` (sources, licenses, columns)
  docs/                    methodology, model matrix, Hawk, writing tasks, sector case studies, manufacturing data
  tests/                   self-tests of the harness
```

Run the harness's own tests with `python -m unittest discover tests` from this directory.

## Licence

Apache-2.0, as FoaMES. Copyright 2026 CLR Technologies Inc.
