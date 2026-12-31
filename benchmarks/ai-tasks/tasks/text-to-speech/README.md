# Text to speech: read an instruction aloud

## Scenario

Operators with their hands busy listen to work instructions instead of reading them. The model
reads an instruction or safety sentence aloud, clearly enough to be understood over the line.

## Data

`instruction-sentences-synthetic` v1.0.0: 20 dev and 30 test sentences written by
`generate.py`: first sentences of the suite's template work instructions and template safety
reminders. Sentences are split by the component they name. Synthetic, Apache-2.0.

## Metric

Primary: word error rate of a speech recognition judge's transcript of the audio against the
sentence. Secondary: character error rate. Both are model-judge scores and are labelled
`model_judge` in results. Choose the judge with `--judge asr=<adapter>` (for example an ASR
adapter for a recognised open model) and report it; the judge's name and revision are stored
in the result. The default judge, `mock:surrogate-asr`, only understands the suite's surrogate
voice and makes results unpublishable. A failed, refused or invalid output (unreadable, or
outside 0.2 to 30 s) counts as an empty transcript. The baseline's audio goes to the same
judge.

## Baseline

`silence`: one second of silence, so the judge hears nothing (WER 1).

## Changes from the original scenario

None. The scenario and metric are as proposed. WER measures intelligibility to one judge, not
naturalness; add a rated naturalness study if that matters for the use.

## Limits

A strong judge can understand poor speech, and a weak one can mishear good speech, so compare
models with the same judge only.

A benchmark score does not establish fitness for safety, quality release or equipment control.
