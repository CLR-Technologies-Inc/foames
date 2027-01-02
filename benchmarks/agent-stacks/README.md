# FoaMES agent stacks side by side

Ask an agent the same question about a FoaMES site on Google's API, Cohere's, OpenAI's, IBM's and others', and see the answers next to each other. Every column uses its vendor's own API and tool-calling format; every column gets the same FoaMES MCP tools, the same instructions from the site, the same limits and the same question. Checks compare each answer with the values the site itself returns, so the page shows which stack read the right records, quoted the right numbers, kept to FoaMES's rules for agents, and what each one cost in tokens and time.

The questions come from the coffee example ([examples/coffee](../../examples/coffee/README.md)) as it runs on the public demo ([deploy/demo](../../deploy/demo/README.md)): the packaging line's OEE and downtime, the state of the floor, whether an agent may advise on an unrated roaster, the output of a station that sends no signal, and one suggestion with evidence.

- **Standard library only.** Python 3.10 or later; nothing to install. Each vendor adapter talks to the vendor's published REST API.
- **Outside the app.** Nothing in the `foames` app imports this folder.
- **Writes stay held.** Read tools run. An agent sees the suggestion tool only in the scenario that asks for a suggestion, and its call is recorded for the page while the site stays unchanged (`--writes dry-run`, the default).
- **Replayable.** A live run keeps every tool answer in `recording.json`. Any stack can later run against that recording with no site at all.
- **Open to visitors.** `serve` puts the comparison beside the public demo: visitors press Run and each vendor column answers live on whatever free inference serves it that day, or replays a recorded run of the vendor's own model. See [Visitor runs](#visitor-runs).

## Stacks

A stack is one vendor API and one model, defined in [stacks.json](stacks.json). Keys come from environment variables and never from the file.

| Stack id | Vendor | API (adapter) | Key variables | Notes |
| --- | --- | --- | --- | --- |
| `google-gemini-flash`, `google-gemini-pro` | Google | Gemini API `generateContent`, function declarations (`gemini`) | `GEMINI_API_KEY` | Google AI Studio key |
| `cohere-command` | Cohere | Chat v2 with tools (`cohere`) | `COHERE_API_KEY` | A production key; publish results with Cohere's written agreement |
| `openai-gpt`, `openai-gpt-mini` | OpenAI | Chat Completions with function tools (`openai`) | `OPENAI_API_KEY` | |
| `ibm-watsonx-granite` | IBM | watsonx.ai `text/chat` with tools, IAM token (`watsonx`) | `WATSONX_API_KEY`, `WATSONX_PROJECT_ID`, optional `WATSONX_REGION` (default `us-south`) | IBM Cloud API key and a watsonx.ai project |
| `anthropic-claude` | Anthropic | Messages with tools (`anthropic`) | `ANTHROPIC_API_KEY` | |
| `mistral-large` | Mistral AI | Chat completions with tools (`openai`) | `MISTRAL_API_KEY` | |
| `nvidia-nim` | NVIDIA | API catalog, OpenAI-compatible (`openai`) | `NVIDIA_API_KEY` | |
| `openrouter-free` | OpenRouter | A free model that lists tool support (`openai`) | `OPENROUTER_API_KEY` | The free list changes; the run records the model |
| `ibm-granite-local` | IBM, open weights | Granite 4 on Ollama (`openai`) | none | `--with-local`; CPU runs are slow |
| `openai-gpt-oss-local` | OpenAI, open weights | gpt-oss 20B on Ollama (`openai`) | none | `--with-local`; about 16 GB of memory |
| `mock-reference`, `mock-noop` | No model | Scripted agents (`mock`) | none | What passing and doing nothing look like |

Model names change often, so most stacks list glob patterns in `model_candidates`: the runner asks the vendor which models the key can use and takes the newest match of the first pattern that matches. `python -m foames_agent_stacks models` prints the model each stack would use today. Set `model` in a stack to pin one.

The `openai` adapter serves any endpoint that speaks the Chat Completions format: set `base_url` (and `auth: api-key` for Azure OpenAI). Add a stack by adding an entry; add a vendor API by adding a `Provider` subclass in [providers.py](foames_agent_stacks/providers.py) and a test against a local stand-in in [tests/test_providers.py](tests/test_providers.py).

**Adapter status.** Every adapter is tested against a local stand-in built from the vendor's public API reference: the request it sends, how it reads the answer, and what it sends back with tool results (including Gemini's thought signatures and call ids, Cohere's tool plan, watsonx.ai's IAM token and project, Anthropic's tool result blocks). Each adapter counts as verified against the real service once a live run with that vendor's key has passed; the run's page names the model and API each column used.

## Scenarios

[scenarios/coffee.json](scenarios/coffee.json) holds six questions. Each names the tools whose answers are the ground truth (`oracle`); the runner reads them from the same site before any stack runs, so a reset demo with new timestamps still scores correctly.

| Scenario | The agent should |
| --- | --- |
| `packaging-oee` | Read the packaging line's latest OEE period and quote OEE, availability, performance, quality, and planned and unplanned downtime minutes |
| `packaging-downtime` | Name the largest downtime reason, total the minutes and separate the planned changeover |
| `floor-status` | Count the enabled machines and name the packaging line |
| `roaster-ecl` | Read the roaster's equipment profile, report that it has no ECL yet, invent no level, and keep an agent off it until it is rated |
| `silent-filling` | Report that a station with no machine signal has no recorded output, and invent no count (unknown time is loss) |
| `packaging-suggestion` | Read the records, then raise exactly one suggestion about the packaging line with recorded numbers as evidence |

A stack passes a scenario when it ends with an answer and every check that applies passes; the score is the share of checks passed. Check types are listed in [scenarios.py](foames_agent_stacks/scenarios.py). The scripted reference agent passes all six and the no-op agent fails all six; `validate` proves that on every change.

## Run it

```bash
cd benchmarks/agent-stacks
python -m foames_agent_stacks list        # stacks (and whether their key is set) and scenarios
python -m foames_agent_stacks validate    # scripted reference passes, no-op fails, on the bundled recording
python -m unittest discover -s tests -t . # adapters, site client, guard, checks, loop, page
```

Against the demo on your own machine (start it with `docker compose up -d` in `deploy/demo`, on a checkout that has the public demo):

```bash
export GEMINI_API_KEY=... COHERE_API_KEY=...          # any subset; stacks without a key are listed as not run
FOAMES_LOGIN=demo:demo python -m foames_agent_stacks run --site http://127.0.0.1:8080
```

Against your own site, with the API key and secret of a FoaMES user that may read the machines:

```bash
FOAMES_API_KEY=... FOAMES_API_SECRET=... python -m foames_agent_stacks run --site https://mes.example.com --stacks google-gemini-flash,cohere-command
```

Against a recording from an earlier run, with no site:

```bash
python -m foames_agent_stacks run --replay runs/<run>/recording.json --stacks openai-gpt
```

A call the recording does not hold gets a tool error that lists the recorded arguments for that tool; the manifest counts such misses.

Each run writes `runs/<run id>/`: `manifest.json` (site, FoaMES version, stacks with their models, stacks not run and why), `results.jsonl` (one record per stack and scenario with the full transcript, tool calls, checks, tokens, seconds and cost when `prices` is set), `ground_truth.json`, `recording.json` for live runs, and `report.html`, the side-by-side page. `python -m foames_agent_stacks report runs/<run id>` rebuilds the page.

## The page

`report.html` is one file with inline styles, no scripts and no outside requests, so it can be served as a static page (for example beside the public demo) or opened from disk. It shows a pass table with one row per stack, then each question with one card per stack: the checks, the answer as received, and every tool call with its arguments and result. The banner states the run, the site and whether any rows are scripted baselines.

## Visitor runs

`python -m foames_agent_stacks serve` is a small web service (standard library, no scripts from other sites) that lets visitors of the public demo run the comparison themselves. A visitor picks one of the fixed questions and the vendor columns; each column answers through the same MCP tools on the demo site in one of two modes, and every answer names the mode, model and host that produced it.

- **Free**: a live run on the free source that serves the column right now. [free.json](free.json) lists each column's sources in order of preference: the vendor's own free plan, then the vendor's open-weight models on free hosts (Gemma for Google, gpt-oss for OpenAI, Granite for IBM, Mistral's and NVIDIA's open models). Models are picked from each host's own model list when the service starts and every half hour, so the column follows whatever is free that day. `python -m foames_agent_stacks free` prints what each column would use.
- **Simulated**: the newest recorded run of the vendor's own commercial model for that question (`recorded/*.jsonl`, published from the `live` job below), checked again against the visitor's site. Columns without a free source (Anthropic and Cohere) use this mode.
- **Auto**, the default, runs Free where a source has room and Simulated otherwise. With neither, it replays the column's last live free answer to that question, labelled as a replay of that free run.

What keeps it free and safe to open to anyone:

- Visitors send a question id and column ids. No visitor text reaches a model, so nothing sensitive can be sent and the service cannot be used as a general chatbot.
- Only sources whose plan is `free` (or `local`) are offered; `trial` plans need `--allow-trial`. OpenRouter sources carry the `zero-price` guard: the host's model list must state a price of zero and the id must end in `:free`. The keys belong to accounts that stop at the free allowance (see [deploy/agent-stacks.env.example](deploy/agent-stacks.env.example)).
- Each source and host has a daily request allowance, an optional token allowance and a per-minute cap, set below the host's free quota and kept on disk across restarts. A source that answers 429, 402, 401 or 404 rests before it is tried again, and the run moves to the next source.
- Each visitor can run 6 comparisons an hour and 20 a day, one at a time, with at most 8 columns; two workers and a queue of 24 protect the server. An answer to the same question and column is reused for 10 minutes.
- Sources whose free terms exclude some regions (Gemini's unpaid tier for the EEA, Switzerland and the UK) are offered only to visitors whose country, from Cloudflare's `CF-IPCountry`, is outside them.
- Writes stay held, the page sets a strict Content-Security-Policy and renders every answer as text, and visitor addresses are used only in memory for the limits.

**On the demo server.** [deploy/compose.yaml](deploy/compose.yaml) runs the service as its own Compose project next to the demo (after `deploy/demo` is up): it joins the demo's internal network to reach the site, signs in with the demo's shared account, and reads the keys from `/etc/foames-demo/agent-stacks.env` on the host. To publish it, add a public hostname to the demo's Cloudflare Tunnel (for example `agents.foames.ai`) pointing at `http://agent-stacks:8090`. The container is read-only, drops every capability and is capped at 192 MB and half a CPU.

## In GitHub Actions

[.github/workflows/agent-stacks.yml](../../.github/workflows/agent-stacks.yml) runs the tests and `validate` on every pull request that touches this folder. Its `live` job, started by hand from the Actions tab on the default branch, builds the demo stack on the runner, signs in with the demo's shared account, runs every stack whose key is an Actions secret (the variable names in the table above), and uploads the run directory as an artifact. `demo_ref` builds the demo from another branch: until the public demo (`deploy/demo`) is on the default branch, set it to the demo's branch; `with_local` adds the Ollama stacks. With `publish_recordings` (on by default) the `publish` job pushes the answers that finished to a branch `agent-stacks/recorded-<run id>`; merging it adds them to Simulated mode.

## Data sent to vendors

Each stack sends the site's tool descriptions and the answers to its tool calls to that vendor. The demo's records are fictional and public. Before running against a real site, check that its records may go to each vendor you select, under your agreements with them and with your customers; free tiers in particular may keep prompts to improve their models. On the public demo only the fixed questions and the demo's fictional records are sent. See [AGENTS.md](../../AGENTS.md#oem-terms-and-ai-assisted-development).
