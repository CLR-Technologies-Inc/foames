# Image-text to text: questions about a workstation photo

## Scenario

A supervisor or an audit checklist asks about a workstation from a photo: are the tools in
place, how many parts bins are stocked, which bin is where. The model answers in a word or a
number.

## Data

`workstation-questions-synthetic` v1.0.0: 40 dev and 60 test 64 x 64 photos drawn by
`generate.py`: a bench with one to four of four hand tools (wrench, screwdriver, hammer,
caliper) and a shelf with one to four coloured parts bins. Each photo has one question of four
kinds: tool count, tool present, bin count, leftmost bin colour. One photo per station.
Synthetic, Apache-2.0.

## Metric

Primary: answer accuracy after normalisation (lower case, punctuation and filler words
dropped, number words read as digits). Secondary: accuracy on the two counting kinds. A
failed or refused item counts as wrong.

## Baseline

`dev-majority-answer`: the dev majority answer for the same question wording.

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

Four tool shapes and four colours on a plain bench. Real workstations are cluttered, and
audit questions need site-specific standards.

A benchmark score does not establish fitness for safety, quality release or equipment control.
