# Writing a task

A task is one folder under `tasks/`, named by its id. `python -m foames_ai_tasks validate
<id>` checks everything below; a task is ready when it passes.

```text
tasks/<id>/
  task.yaml        what the task is: schemas, metrics, dataset, baseline
  manifest.yaml    the dataset: source, licence, seed, splits, hash
  generate.py      generate(seed, ctx) -> items
  scorer.py        METRICS, check, item_stats, aggregate, oracle, examples
  baseline.py      NAME, make(dev_items, ctx) -> predict
  README.md        scenario, data, metric, baseline, changes, limits, notice
  rubric.yaml      rated tasks only
```

The files use a strict subset of YAML (block and flow mappings and sequences, plain and quoted
scalars, `|` and `>` block scalars, comments). Anchors, tags and unquoted numeric keys raise
an error, so a file reads the same here as in any full YAML library. Quote a flow-mapping
value that contains a comma.

## task.yaml

| Field | Meaning |
|---|---|
| `id`, `version` | the folder name and a `MAJOR.MINOR.PATCH` version; bump it when inputs, outputs or scoring change |
| `family` | `text`, `mixed-input`, `vision-video-3d`, `audio`, `tables-forecasting`, `robotics-learning` or `graph` |
| `description` | one paragraph for the model's operator |
| `input_schema`, `output_schema` | JSON-schema subset: `type`, `required`, `properties`, `items`, `enum`, `const`, `minimum`/`maximum`, `minItems`/`maxItems`, `minLength`/`maxLength`, `pattern`, `additionalProperties: false`, and `format: path` for files |
| `dataset`, `split` | the manifest id and the split that is scored (normally `test`) |
| `primary_metric`, `secondary_metrics` | names from `scorer.METRICS` |
| `baseline` | `baseline.NAME` |
| `license` | the task definition's licence |
| optional | `kind: episodic` with `max_steps`; `scoring: rated`; `judges`; `timeout_s` |

## manifest.yaml and generate.py

The manifest records `id`, `version`, `title`, `source` (type and description), `generator`,
`seed`, `license` (`spdx`, `holder`, `redistribution`), `sha256`, `splits` with item counts,
`split_rule` (`group`, `time` or `item`) and its `group_key`, and the statements
`contains_personal_data: false`, `contains_recorded_voice` and `consent`.

`generate(seed, ctx)` returns a list of items, each `{"id", "split", "group", "input",
"reference"}`. Media go through `ctx`: `ctx.png(rel, image)`, `ctx.wav(rel, samples, rate)`,
`ctx.frames(rel, frames, fps)`, `ctx.points(rel, points)` and `ctx.text(rel, content)` write a
file and return the relative path to put in the item; `ctx.speak(text, rate)` renders speech
with the voice chosen at generation time. Use `foames_ai_tasks.synth.Rng(seed)` for every
random choice, so the dataset is identical on every machine.

Record the hash with `python -m foames_ai_tasks generate <id> --record`. Speech tasks keep
their hash under `sha256: {surrogate: ...}`, for the default voice. Change the generator and
`validate` reports the new hash; record it and bump the dataset version.

Keep dev and test apart: split related parts, machines, documents or procedures by `group`,
and time series by time. `validate` rejects test items whose input also appears in dev.

## scorer.py

```python
METRICS = {"macro_f1": {"higher_is_better": True, "description": "..."}, ...}

def check(pred, item, ctx):          # optional: raise Malformed for an invalid prediction
def item_stats(pred, item, ctx):     # per-item numbers; pred is None for a failed item
def aggregate(stats, items, ctx):    # metric values from the per-item numbers
def oracle(item, out_dir, ctx):      # the best answer, for the mock adapter's oracle mode
def examples(ctx):                   # known correct, incorrect and malformed predictions
```

The runner has already checked each prediction against `output_schema`; `check` adds the
task's own rules (a label from the list, an image of the right size) and may attach parsed
data under keys that start with `_`. `item_stats` must give a failed item (`pred is None`)
the metric's worst value. `aggregate` runs inside the bootstrap, so keep it cheap and move
heavy work into `item_stats`. Paths in predictions are relative to the run folder: open them
with `ctx.resolve(path)`, and dataset files with `ctx.media(rel)`.

`examples(ctx)` returns cases built with `taskkit.example(name, kind, items, outputs,
expect)`, at least one each of `correct`, `incorrect` and `malformed`, with the exact metric
values they must produce. The unit tests and `validate` run them for every task.

Optional names: `ORACLE` (the score the oracle must reach: by default a primary of at least
1.0; a lower-is-better metric sets `{"max": 0.0}`, and `{"metric": name, ...}` checks a
secondary instead), `BOOTSTRAP` (resample count), `JUDGED_METRICS` (metrics that depend on a judge
model), and for episodic tasks `make_env(item)` and `oracle_policy(item, observation)`.

## baseline.py

```python
NAME = "majority-class"


def make(dev_items, ctx):
	label = most_common([i.reference for i in dev_items])
	return lambda item, out_dir: {"label": label}
```

A trivial baseline may look at the dev split, never at test references. Episodic baselines
return `predict(item, observation) -> action`.

## Rated tasks

Set `scoring: rated`, add `rubric.yaml` (`id`, `version`, `instructions`, `scale`, and
`criteria` with `id`, `description`, `anchors` and, for several output types, `output`), and
give the scorer automatic secondaries that are cheap to compute. The primary metric is
`rubric_score`; it comes from `blind`, the raters' sheets and `score --ratings`.

## README.md

Sections, in this order: `## Scenario`, `## Data`, `## Metric`, `## Baseline`,
`## Changes from the original scenario`, `## Limits`, ending with the line "A benchmark score
does not establish fitness for safety, quality release or equipment control."
