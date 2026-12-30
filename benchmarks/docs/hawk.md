# Running the benchmark with Hawk

[Hawk](https://hawk.metr.org) is METR's open-source platform for running AI agent evaluations, released under the MIT licence ([source](https://github.com/METR/hawk)). It runs [Inspect AI](https://inspect.aisi.org.uk/) eval sets described in YAML: a grid of tasks, agents and models, with per-sample limits, a spend cap and Inspect-format logs. The FoaMES benchmark is an Inspect task, `foames_bench/foames_bench`, so Hawk runs it directly.

This page covers the free ways to run it: `hawk local` on your own machine and the **Hawk benchmark** GitHub Actions workflow on a hosted runner. Model calls follow the provider's own terms: the smoke config makes none, free model tiers and local Ollama models cost nothing to call, and paid models bill your own key.

## What runs where

| Step | Where it runs |
| --- | --- |
| Prepare the task workspace from the FoaMES checkout | Host (the machine running `hawk local`) |
| Agent works on the workspace | Inspect sandbox: Docker with [sandbox/compose.yaml](../sandbox/compose.yaml), the same image as `foames-bench run` |
| Grade with hidden tests, regression tests and manufacturing invariants | Host, in the benchmark's own sandbox (Docker or Linux namespaces), the same grader as `foames-bench run` |

The sandbox receives only a packed copy of the workspace. When the agent stops, its working tree comes back as an archive that is checked member by member: paths must stay inside the workspace, every link must resolve inside it once the whole tree is unpacked, and the host's own Git directory and harness files replace the agent's copies before grading. The hidden tests, reference solutions and the checkout stay on the host for the whole run.

## Install

Hawk needs Python 3.13 or later and Docker.

```bash
git clone https://github.com/CLR-Technologies-Inc/foames.git
cd foames
docker build -t foames-bench-agent benchmarks/sandbox
pip install "hawk[cli,runner]" inspect-ai inspect-swe openai
pip install -e benchmarks
export FOAMES_REPO=$PWD
```

`FOAMES_REPO` tells an installed copy of the benchmark where the tasks and the FoaMES code under test live. Hawk installs the task package from the eval set, so the variable keeps every run pointed at your checkout.

## Eval sets

| Config | Agent | Models | Model cost |
| --- | --- | --- | --- |
| [hawk/smoke.eval-set.yaml](../hawk/smoke.eval-set.yaml) | Inspect's `empty_attempt` (leaves the workspace untouched) | Inspect's mock model | None: no provider calls |
| [hawk/free-models.eval-set.yaml](../hawk/free-models.eval-set.yaml) | [inspect_swe](https://github.com/meridianlabs-ai/inspect_swe) `opencode` (MIT) | OpenRouter `:free` models | Free tier, with its rate limits |

```bash
hawk local eval-set benchmarks/hawk/smoke.eval-set.yaml
hawk local eval-set benchmarks/hawk/free-models.eval-set.yaml --secret OPENROUTER_API_KEY
inspect view                            # browse the logs
```

The smoke set is the Hawk form of the no-op control in `foames-bench validate`: each sample must be graded as a failure, which shows that Hawk loaded the task, the workspace reached the sandbox and came back, and the grader ran. [scripts/check_hawk_smoke.py](../scripts/check_hawk_smoke.py) checks that from the logs.

### Run on your own hardware with Ollama

Add a model block to an eval set to use a model served by [Ollama](https://ollama.com) on the same machine. Inspect's `ollama` provider reads `OLLAMA_BASE_URL` (default `http://localhost:11434/v1`).

```yaml
models:
  - package: openai
    name: ollama
    items:
      - name: qwen2.5-coder:14b
```

### Other agents and models

Replace the `agents` block with another inspect_swe agent (`claude_code`, `codex_cli`, `gemini_cli`) or a solver such as METR's `metr_agents/react` under `solvers`. Inspect proxies every model call from the agent back to the models listed in the eval set, so any agent can run against any listed model. Paid models bill the provider key you pass with `--secret`; set `spend_cap` (dollars for the whole eval set) and `cost_limit` (dollars per sample) to bound a run.

Task arguments go under the task item's `args`:

| Argument | Default | Meaning |
| --- | --- | --- |
| `tasks` | every task in the tier and suite | Comma-separated task ids |
| `tier`, `suite` | `pure`, `core` | As for `foames-bench run --tier --suite` |
| `agent` | `claude_code` | inspect_swe agent used when the eval set names none; the configs here set `""` and name the agent in `agents` |
| `sandbox_type` | `docker` | `docker` (compose file above) or `local` (the agent runs on the host, for debugging only) |
| `grade_sandbox` | `auto` | Isolation for grading on the host: `auto`, `docker` or `unshare` |
| `repo` | `$FOAMES_REPO` | FoaMES checkout to benchmark |

## GitHub Actions

The **Hawk benchmark** workflow ([.github/workflows/hawk-bench.yml](../../.github/workflows/hawk-bench.yml)) runs `hawk local --direct` on an `ubuntu-latest` runner:

- **smoke** runs on every pull request that changes the Inspect front end, the sandbox or the Hawk configs, and on manual dispatch.
- **free-models** runs on manual dispatch from the default branch with the `OPENROUTER_API_KEY` Actions secret ([free-tier-runs.md](free-tier-runs.md) covers adding keys).

Each run uploads its Inspect logs as an artifact for 14 days.

## Hawk on AWS

A full Hawk deployment adds a web viewer, a results warehouse, a shared model proxy and Kubernetes sandboxes. It runs in your own AWS account from Hawk's Pulumi project and bills AWS for its always-on services (cluster control plane, database, load balancer, NAT gateway). The task runs there once the runner image carries a FoaMES checkout at `FOAMES_REPO` and the task uses a Kubernetes sandbox; see [Deploying Hawk on AWS](https://hawk.metr.org/getting-started/).

## Credit

Hawk is developed by [METR](https://metr.org) and released under the MIT licence. Inspect AI is developed by the UK AI Security Institute (MIT). inspect_swe is developed by Meridian Labs (MIT). FoaMES uses them as external tools and vendors none of their code.
