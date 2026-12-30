# Audio-text to text: questions about a spoken note

## Scenario

A supervisor asks about a spoken note without listening to it: which machine, why it stopped,
for how long. The model answers from the audio directly.

## Data

`spoken-note-questions-synthetic` v1.0.0: 24 dev and 36 test template operator notes spoken by
the voice chosen when the data is generated, over light machine noise (10 to 20 dB SNR), each
with one question about a fact in the note (machine, reason, minutes down, part number or stop
time). Notes are split by machine type. The default surrogate tone voice makes results
unpublishable (see `automatic-speech-recognition` for using a text-to-speech program). No
person's voice is recorded.

## Metric

Primary: answer accuracy after normalisation (lower case, punctuation and filler words dropped,
leading zeros removed). Secondary: best token F1 over the accepted answers. A failed or refused
item scores 0.

## Baseline

`dev-most-common-answer`: for each question, the answer seen most often for it in dev.

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

Template notes with one fact per question. Real notes ramble, correct themselves and use plant
slang.

A benchmark score does not establish fitness for safety, quality release or equipment control.
