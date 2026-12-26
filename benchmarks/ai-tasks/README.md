# FoaMES AI task suite

A vendor-neutral benchmark of AI models on 52 manufacturing task types. Every model sees the
same data, through the same adapter interface, and is scored by the same code, so results for
different models on one task compare directly.

- **52 tasks, one folder each.** A task is a `task.yaml`, a dataset manifest, a dataset
  generator, a scorer, a trivial baseline and a README that records the scenario, the metric
  and any change from the original specification.
- **Any model, one interface.** The runner sends each input to an adapter that you supply: a
  command line that speaks JSON lines, or a Python class. The suite ships a mock adapter for
  its own tests and contains no model integrations. See [docs/adapter-protocol.md](docs/adapter-protocol.md).
- **One result per run.** Each run writes one JSON result with the task and dataset versions,
  the dataset hash, the exact model revision, settings, seed, hardware, scores with 95 %
  intervals, latency, memory, cost and failures. See [docs/results-format.md](docs/results-format.md).
- **Standard library only.** Python 3.10 or later and nothing else. The suite is a standalone
  development tool beside the FoaMES app: the `foames` app never imports it, and installing or
  testing FoaMES needs nothing from here.

> A benchmark score does not establish fitness for safety, quality release or equipment control.

## Quick start

```bash
cd benchmarks/ai-tasks
python -m foames_ai_tasks list                      # the 52 tasks
python -m foames_ai_tasks validate                  # the whole suite, with the mock adapter (about 3 minutes)
python -m foames_ai_tasks run text-classification --adapter "cmd:python my_adapter.py" --out runs/tc-mymodel
python -m foames_ai_tasks report runs/tc-mymodel runs/tc-othermodel --out reports/text-classification
pip install -e .                                    # optional: adds the `foames-ai-tasks` command
```

`run` generates the task's dataset on first use (into `.data/`, or `FOAMES_AI_TASKS_DATA`),
checks its hash against the manifest, sends every test item to the adapter, scores the
answers and the trivial baseline, and writes `result.json` into the run folder beside the raw
predictions. `score RUN_DIR` rescores a run from its saved predictions and gives the same
numbers every time.

## Tasks

The scenarios and metrics started from the suite's original scenario list; each task's README
records what changed and why.

### Text (12)

| Task | Scenario | Primary metric | Trivial baseline | Scoring |
|---|---|---|---|---|
| [feature-extraction](tasks/feature-extraction/README.md) | Embed work instructions for search | `recall_at_10` | `random-vectors` | automatic |
| [fill-mask](tasks/fill-mask/README.md) | Predict a missing process term | `top5_accuracy` | `frequent-terms` | automatic |
| [question-answering](tasks/question-answering/README.md) | Find a setting in a procedure | `token_f1` | `first-setting` | automatic |
| [sentence-similarity](tasks/sentence-similarity/README.md) | Match duplicate defect descriptions | `spearman` | `token-jaccard` | automatic |
| [summarization](tasks/summarization/README.md) | A shift's downtime log | `fact_coverage` | `lead-3` | automatic |
| [table-question-answering](tasks/table-question-answering/README.md) | Answer from a production table | `answer_accuracy` | `first-cell` | automatic |
| [text-classification](tasks/text-classification/README.md) | Downtime reason | `macro_f1` | `majority-class` | automatic |
| [text-generation](tasks/text-generation/README.md) | Shift handover | `rubric_score` | `event-list` | rated |
| [text-ranking](tasks/text-ranking/README.md) | Reorder procedure search results | `ndcg_at_10` | `keep-search-order` | automatic |
| [token-classification](tasks/token-classification/README.md) | Tag parts, machines and dates | `entity_f1` | `all-outside` | automatic |
| [translation](tasks/translation/README.md) | Work instructions with a glossary | `chrf` | `copy-source` | automatic |
| [zero-shot-classification](tasks/zero-shot-classification/README.md) | Unseen defect categories | `macro_f1` | `first-category` | automatic |

### Mixed input (9)

| Task | Scenario | Primary metric | Trivial baseline | Scoring |
|---|---|---|---|---|
| [any-to-any](tasks/any-to-any/README.md) | Shift handover pack | `rubric_score` | `copy-log` | rated |
| [audio-text-to-text](tasks/audio-text-to-text/README.md) | Questions about a spoken note | `answer_accuracy` | `dev-most-common-answer` | automatic |
| [document-question-answering](tasks/document-question-answering/README.md) | Values on material certificates | `anls` | `dev-most-common-answer` | automatic |
| [image-text-to-image](tasks/image-text-to-image/README.md) | Mark up a part from instructions | `edit_success_rate` | `identity` | automatic |
| [image-text-to-text](tasks/image-text-to-text/README.md) | Questions about a workstation photo | `answer_accuracy` | `dev-majority-answer` | automatic |
| [image-text-to-video](tasks/image-text-to-video/README.md) | Animate an assembly step | `rubric_score` | `still-clip` | rated |
| [video-text-to-text](tasks/video-text-to-text/README.md) | Skipped assembly step | `answer_accuracy` | `dev-majority-answer` | automatic |
| [visual-document-retrieval](tasks/visual-document-retrieval/README.md) | Pages in scanned manuals | `ndcg_at_10` | `manual-order` | automatic |
| [visual-question-answering](tasks/visual-question-answering/README.md) | Is the component fitted? | `answer_accuracy` | `dev-majority-answer` | automatic |

### Images, video and 3D (19)

| Task | Scenario | Primary metric | Trivial baseline | Scoring |
|---|---|---|---|---|
| [depth-estimation](tasks/depth-estimation/README.md) | Bin fill depth | `abs_rel` | `dev-mean-depth` | automatic |
| [image-classification](tasks/image-classification/README.md) | Good or defective surface | `macro_f1` | `majority-class` | automatic |
| [image-feature-extraction](tasks/image-feature-extraction/README.md) | Visually similar defects | `recall_at_10` | `random-vectors` | automatic |
| [image-segmentation](tasks/image-segmentation/README.md) | Defect area | `mean_iou` | `all-background` | automatic |
| [image-to-3d](tasks/image-to-3d/README.md) | Reconstruct a part from views | `chamfer_mm` | `dev-mean-box` | automatic |
| [image-to-image](tasks/image-to-image/README.md) | Normalise inspection lighting | `ssim` | `identity` | automatic |
| [image-to-text](tasks/image-to-text/README.md) | Part labels and nameplates | `cer` | `dev-most-common-text` | automatic |
| [image-to-video](tasks/image-to-video/README.md) | Run the conveyor | `rubric_score` | `still-clip` | rated |
| [keypoint-detection](tasks/keypoint-detection/README.md) | Fixture alignment points | `pck_10` | `dev-mean-positions` | automatic |
| [mask-generation](tasks/mask-generation/README.md) | Part from a point prompt | `mean_iou` | `fixed-disk` | automatic |
| [object-detection](tasks/object-detection/README.md) | Surface defects | `map_50_95` | `dev-mean-boxes` | automatic |
| [text-to-3d](tasks/text-to-3d/README.md) | Simple fixture shapes | `dimensional_score` | `dev-mean-box` | automatic |
| [text-to-image](tasks/text-to-image/README.md) | Illustrate a work instruction | `rubric_score` | `blank-plate` | rated |
| [text-to-video](tasks/text-to-video/README.md) | Safety procedure clip | `rubric_score` | `static-clip` | rated |
| [unconditional-image-generation](tasks/unconditional-image-generation/README.md) | Surface texture samples | `kid` | `dev-mean-image` | automatic |
| [video-classification](tasks/video-classification/README.md) | Conveyor cell state | `macro_f1` | `majority-class` | automatic |
| [video-to-video](tasks/video-to-video/README.md) | Stabilise line footage | `ssim` | `identity` | automatic |
| [zero-shot-image-classification](tasks/zero-shot-image-classification/README.md) | Unseen part types | `macro_f1` | `first-label` | automatic |
| [zero-shot-object-detection](tasks/zero-shot-object-detection/README.md) | Unseen tools and parts | `map_50_95` | `whole-image-box` | automatic |

### Audio (6)

| Task | Scenario | Primary metric | Trivial baseline | Scoring |
|---|---|---|---|---|
| [audio-classification](tasks/audio-classification/README.md) | Abnormal machine sound | `macro_f1` | `majority-class` | automatic |
| [audio-to-audio](tasks/audio-to-audio/README.md) | Remove machine noise from speech | `si_sdr_improvement` | `identity` | automatic |
| [automatic-speech-recognition](tasks/automatic-speech-recognition/README.md) | Operator notes in noise | `wer` | `empty-transcript` | automatic |
| [text-to-audio](tasks/text-to-audio/README.md) | Alert sounds | `rubric_score` | `single-beep` | rated |
| [text-to-speech](tasks/text-to-speech/README.md) | Read an instruction aloud | `wer` | `silence` | automatic |
| [voice-activity-detection](tasks/voice-activity-detection/README.md) | Speech in shop-floor audio | `frame_f1` | `all-speech` | automatic |

### Tables and forecasting (3)

| Task | Scenario | Primary metric | Trivial baseline | Scoring |
|---|---|---|---|---|
| [tabular-classification](tasks/tabular-classification/README.md) | Pass or fail from process data | `pr_auc` | `dev-prevalence` | automatic |
| [tabular-regression](tasks/tabular-regression/README.md) | Predict cycle time | `mae` | `dev-median` | automatic |
| [time-series-forecasting](tasks/time-series-forecasting/README.md) | Daily line throughput | `mase` | `seasonal-naive` | automatic |

### Robotics and learning (2)

| Task | Scenario | Primary metric | Trivial baseline | Scoring |
|---|---|---|---|---|
| [reinforcement-learning](tasks/reinforcement-learning/README.md) | Sequence jobs in a simulated cell | `mean_return` | `earliest-due-date` | automatic, episodic |
| [robotics](tasks/robotics/README.md) | Pick and place in simulation | `success_rate` | `straight-line` | automatic, episodic |

### Graph (1)

| Task | Scenario | Primary metric | Trivial baseline | Scoring |
|---|---|---|---|---|
| [graph-machine-learning](tasks/graph-machine-learning/README.md) | Links in a part and process network | `mrr` | `degree` | automatic |

## Data rules

Every dataset is synthetic and generated by the task's `generate.py` from a fixed seed, so the
suite carries no data files and regenerates identical data anywhere. The manifest records the
source, the licence (Apache-2.0, redistribution allowed) and the dataset hash. PNG files are
hashed by their pixels, so the hash holds across zlib builds; `validate` regenerates each
dataset and checks the hash on every run.

- No customer data, personal data, credentials, internal host names, or text copied from
  vendor manuals or standards. `python -m foames_ai_tasks scan` checks every task folder and
  generated dataset for secrets and personal data, and `validate` fails on any finding.
- Speech tasks use synthetic voices only. The default surrogate voice (one tone per character)
  exercises the pipeline end to end; runs on it are marked unpublishable. Pass
  `--voice "cmd:<tts command>"` to `generate` and `run` for a publishable run with a real
  synthetic voice. No person is recorded.
- Dev and test splits are kept apart and checked for overlapping inputs. Time series are split
  by time; related parts, machines, documents and procedures are split by group. Use the test
  split only for evaluation: never for training or prompt tuning.

## Measurement rules

- Every result carries the trivial baseline's score on the same items, beside the model's.
- Each task is reported on its own. The report never combines unlike metrics into one score.
- Failed, refused and malformed items stay in the score at the metric's worst value and are
  counted in `failures`; nothing is dropped.
- Scores carry 95 % bootstrap intervals over items (1000 resamples by default, seeded per
  task; a task with a costly metric states a smaller count in its README).
- **Rated tasks** (generated text, images, video, sound and mixed outputs) publish their
  rubric in `rubric.yaml`. `blind` makes a packet of shuffled, anonymised outputs from the
  model runs and the baseline; at least two human raters fill in the ratings sheet; `score
  --ratings` computes the rubric score and Krippendorff's alpha. Without two complete human
  ratings the primary reads "not measured". Ratings from a model are labelled `model_judge`,
  as are automatic scores that depend on a model judge (for example speech re-transcription).
- A result is publishable only when every condition holds: a real adapter (not the mock), an
  exact model revision, the full split, a dataset whose hash matches the manifest, real judges
  and voices where the task uses them, and at least one measured metric. `report` leaves out
  unpublishable results unless asked, and lists the reasons for each.

## Writing a task

[docs/writing-tasks.md](docs/writing-tasks.md) describes the folder layout, the scorer and
baseline interfaces, and the checks a task must pass.

## Layout

```text
ai-tasks/
  foames_ai_tasks/      runner, scoring, adapters, mock adapter, results, report, scan, generators
  tasks/<id>/           task.yaml, manifest.yaml, generate.py, scorer.py, baseline.py, README.md
                        (+ rubric.yaml for rated tasks)
  tests/                unit tests: python -m unittest discover -s tests -t .
  docs/                 adapter protocol, results format, writing tasks
```

## Licence

Apache-2.0, like the rest of FoaMES. The generated datasets are Apache-2.0 as well.
