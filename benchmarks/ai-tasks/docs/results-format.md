# Results format

Every run writes `result.json` into its run folder, beside `run.json` (how the run was
started), `predictions.jsonl` (every item's raw answer and status), `baseline-predictions.jsonl`
and the files the adapter generated under `outputs/`. `score RUN_DIR` recomputes the result
from those files, and repeating it gives the same scores.

The format identifier is `foames-ai-tasks/result/1`. `foames_ai_tasks/results.py` holds the
schema, and the suite checks every result it writes or reads against it.

| Field | Content |
|---|---|
| `format` | `foames-ai-tasks/result/1` |
| `task` | `id`, `version`, `family`, `kind` (`predict` or `episodic`), `scoring` (`automatic` or `rated`) |
| `dataset` | `id`, `version`, `sha256` (the generated dataset), `manifest_sha256_match` (`true` or `false`; `null` for a speech task run with a voice the manifest has no hash for), `generator_sha256` (the code the dataset was generated from), `license`, `source`, `split`, `items`, `voice` (speech tasks) |
| `model` | `name` and `revision`, as the adapter's `hello` answer gave them |
| `adapter` | `spec` (the `--adapter` value) and `version` |
| `settings` | the `--setting key=value` pairs, such as temperature or prompt variant |
| `seed` | the `--seed` value |
| `hardware` | `platform`, `machine`, `processor`, `cpu_count`, `python` of the machine running the suite, plus any `hardware` object the adapter's `hello` answer reports (for example GPU model) |
| `scores` | `primary` and `secondary`: each with `metric`, `value`, `ci95` (95 % bootstrap interval), `higher_is_better` and `source` |
| `baseline` | the task's trivial baseline on the same items: `name`, `primary`, `secondary`, `failures` |
| `latency_ms` | `median`, `p95` and `calls`, per adapter call, failed and timed-out calls included |
| `peak_memory_mb` | `value` and the `method` it was measured with |
| `cost_usd` | `value` and `known` (true when the adapter reported a run total, or a cost for every call) |
| `failures` | `count`, `refused`, `malformed`, `error`, `judge` and the failed `items` |
| `judges` | the judge adapters used, with their names and revisions |
| `extra` | task-specific extras, such as `rater_agreement_alpha`, `raters`, `rater_type` and `rubric_score_by_output` for rated tasks |
| `date` | UTC time of scoring |
| `publishable` / `unpublishable_reasons` | whether the result may be published, and why not |
| `notice` | "A benchmark score does not establish fitness for safety, quality release or equipment control." |

## Score sources

- `automatic`: computed by the scorer from the outputs and the references. A rated task whose items all failed gets the scale minimum under this label, with `raters: 0`.
- `human`: from at least two blinded human raters, with agreement in `extra`.
- `model_judge`: from a model rater, or from an automatic metric that depends on a judge model.
- `not_measured`: the value is null, for example a rated task before ratings exist.

## Failures

A refused, failed or malformed item stays in the score at the metric's worst value (for
example an empty label, a black image or silence) and is counted under `failures`. The item
count in `dataset.items` always equals the number of items in the split, or the `--limit`.

## Publishable results

A result is publishable only when the adapter is a real one (not the mock), the model
revision is exact, the whole split ran, the dataset hash matches the manifest, any judge and
voice are real, and at least one metric was measured. A speech dataset generated with a real
voice has a hash of its own, which the manifest cannot hold in advance; the result records that
hash and `generator_sha256`, so anyone with the same voice command can regenerate the dataset
and compare. `report` publishes only these, unless
`--include-unpublishable` is given, and then shows the reasons.
