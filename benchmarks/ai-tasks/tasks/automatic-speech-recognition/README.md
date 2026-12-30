# Automatic speech recognition: operator notes in noise

## Scenario

Operators dictate short notes at the machine instead of typing. The model transcribes them over
motor hum and rattles so the note lands in the shift log.

## Data

`spoken-notes-noise-synthetic` v1.0.0: 24 dev and 36 test template notes ("press 4 down 20
minutes jam") spoken by the voice chosen when the data is generated and mixed with synthetic
motor hum and rattles at 5 to 20 dB SNR (kept in item metadata). Notes are split by machine
type. No person's voice is recorded.

The default `surrogate` voice turns each character into a tone. It lets the suite test every
step end to end, and results on it are marked unpublishable. For a published result, generate
the data with a text-to-speech program, for example `foames-ai-tasks generate
automatic-speech-recognition --voice "cmd:espeak-ng -v en-us -w {wav} -f {text}"`, run with the
same `--voice`, and record the program and version. The dataset hash in the result identifies
the exact audio.

## Metric

Primary: word error rate over the split (word edits over reference words, lower case,
punctuation removed). References write numbers as digits, so adapters should too. Secondary:
character error rate. A failed or refused item counts as an empty transcript.

## Baseline

`empty-transcript`: no words, so WER is exactly 1.

## Changes from the original scenario

Speech comes from synthetic voices only, which the data rules allow. Synthetic speech is
cleaner than real operators, so expect real-world WER to be higher.

## Limits

Template wording, one voice per dataset, synthetic noise. A site that adopts speech logging
needs consented recordings of its own operators and noise.

A benchmark score does not establish fitness for safety, quality release or equipment control.
