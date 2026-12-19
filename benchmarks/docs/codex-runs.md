# Repeated Codex benchmark runs

The named configurations select one model and effort explicitly:

| Agent | Requested model | Effort |
| --- | --- | --- |
| `codex-gpt-6.2-sol-xhigh` | `gpt-6.2-sol` | xhigh |
| `codex-gpt-6.2-astra-xhigh` | `gpt-6.2-astra` | xhigh |
| `codex-gpt-6.1-sol-xhigh` | `gpt-6.1-sol` | xhigh |

Select the 6.1 configuration explicitly when 6.2 is unavailable. A failed model request remains a failed run; the harness never substitutes a model. The compatibility name `codex-frontier` now pins 6.2 Astra at xhigh too, instead of selecting whichever default the user's CLI happens to have.

The command uses `codex exec --json --model ... --config model_reasoning_effort=...`, ignores user configuration and uses an ephemeral session. The former `--full-auto` flag is absent from the installed CLI's help. The approval/sandbox bypass flag is intended only inside the benchmark's external Docker sandbox. Run published comparisons with `--sandbox docker`; a desktop or `--sandbox none` experiment remains exploratory.

## Runtime and cost evidence

Before each configured Codex run, the harness runs `codex --version` inside the same sandbox. `runtime.json` and the result row retain that output, the requested model, effort and expanded command. The experiment manifest retains the configured command and version probe. A missing, failed, empty or timed-out version probe stops before model execution, with the failure retained. These fields attest what the harness requested and which CLI ran; they do not attest a provider's internal model weights.

Codex's `input_tokens` includes its cached subset. The parser stores uncached input and cached input separately, so a cached token is charged once. Only completed-turn usage is counted; intermediate usage does not inflate totals. Missing, invalid and all-zero placeholder tariffs produce `cost_usd: null` and `cost_source: unknown`. A supplied valid tariff produces an estimate, not a provider bill. Explicit provider-reported cost or a separately configured known local cost keeps its existing treatment.

All named Codex configurations leave tariffs unset. Supply current input, cached-input and output prices for your provider before estimating spend. `--cap-usd` stops starting new runs when recorded estimates reach the cap. A running call can exceed it, and unreported usage cannot establish actual spend; use provider-side budget controls for a hard limit.

## Keyless executable compatibility

Benchmark checks includes a separate Linux job that builds the sandbox with `@openai/codex@0.172.0`, runs the actual container's `codex --version` and `codex exec --help`, and calls `configure_codex_run.verify_cli` on those outputs. Both container commands use `--network none`, with no credentials or model request. The job retains the image identity, source commit, version, help and compatibility result as a per-commit artifact. Its build and probe steps have shorter limits than the job so an always-upload step can retain available evidence after failure.

A successful compatibility artifact establishes the pinned executable version and required flags for that image. Authentication, provider behavior, token billing and model task outcomes still require a credentialed experiment. The existing Python-only isolation job independently checks sandbox boundaries and scripted runtime provenance without installing Codex.

## Prepare a controlled experiment

Use the same FoaMES commit, task set, prompts, image and machine for each model, and at least five repetitions per task. Keep the six core tasks separate from the sector suite when comparing coverage. One shared analysis across many fixtures is a different experiment from independent model starts on each task.

The optional **Codex benchmark (manual)** workflow runs only on explicit dispatch. It requires `OPENAI_API_KEY` as an Actions secret, the committed exact CLI lock, at least five repetitions, a spend estimate cap and three explicit provider tariffs. Only the inference step maps that repository secret to `CODEX_API_KEY`, the environment variable supported by direct `codex exec` automation ([Authenticate in automation](https://learn.chatgpt.com/docs/non-interactive-mode)). Each Codex agent explicitly includes that variable in its sandbox environment list; unrelated agents do not inherit it through the global passthrough list. No key value is written to commands, version metadata or logs, and no saved `auth.json` or login directory is mounted.

The workflow builds the existing sandbox from the committed Codex npm lock, verifies the image's version/help before inference and uses the immutable local image ID for every repetition. Version `0.172.0` and every platform archive integrity are reviewable in `sandbox/npm-agents-lock.json`; they are not auto-updated. Actual model access is checked by the provider when the requested model runs.

The workflow preserves every result, patch, prompt, stdout/stderr, runtime record, image inspection, CLI help/version, source commit and run plan as an artifact, including partial output from failed or capped runs. The inference step has a 340-minute limit inside the 360-minute job budget, leaving time for the always-upload step after an inference timeout. It reports incomplete coverage as a job failure and does not publish or commit rankings automatically. Download the artifact before its retention period ends. The image ID records the built environment; rebuilding an image later can change its OS/dependency bytes, so archive the image itself when exact later replay is required.

For a local Docker host, first build and inspect the same pinned image:

```bash
docker build --build-arg PYTHON_DIGEST=sha256:<reviewed-digest> -t foames-bench-codex:0.172.0 benchmarks/sandbox
docker run --rm foames-bench-codex:0.172.0 codex --version > codex-version.txt
docker run --rm foames-bench-codex:0.172.0 codex exec --help > codex-exec-help.txt
```

From the repository root, prepare a new plan using your actual current tariffs. The price values below are placeholders you must replace, not provider prices:

```bash
python benchmarks/scripts/configure_codex_run.py \
  --agent codex-gpt-6.2-sol-xhigh --suite core --reps 5 --cap-usd "$CAP_USD" \
  --input-per-mtok "$INPUT_PER_MTOK" --cached-input-per-mtok "$CACHE_PER_MTOK" \
  --output-per-mtok "$OUTPUT_PER_MTOK" --codex-version 0.172.0 \
  --image foames-bench-codex:0.172.0 --version-file codex-version.txt \
  --help-file codex-exec-help.txt --out benchmarks/runs/codex-sol-experiment
```

Planning does not make model requests and refuses to overwrite an existing experiment. Inspect `run-plan.json`, record `docker image inspect` with the experiment, set `CODEX_API_KEY` in your shell using your approved API credential, and execute the recorded argument list from `benchmarks/`. The Codex agent's sandbox configuration forwards the variable by name; its value is not part of the argument list or runtime metadata.

```python
import json
import subprocess
from pathlib import Path

plan = json.loads(Path("runs/codex-sol-experiment/run-plan.json").read_text())
subprocess.run(plan["command"], check=True)
```

An unavailable Docker sandbox, CLI version or model must be resolved explicitly. Record incomplete runs and unknown costs as such; they do not establish a model ranking or successful reproducibility. The configuration, parser and planning tests use synthetic commands and fixtures, without paid model calls. Keyless CI checks actual executable startup and help; model authentication and task outcomes require a real credentialed experiment.
