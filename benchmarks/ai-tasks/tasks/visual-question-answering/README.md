# Visual question answering: is the component fitted?

## Scenario

At the end of an assembly step, an operator or a camera checks the board. The model answers
questions about the photo: whether a named component is fitted, or how many are missing.

## Data

`assembly-check-synthetic` v1.0.0: 40 dev and 60 test 64 x 64 photos of a drawn board with five
component footprints (capacitor, relay, fuse, connector, heat sink), drawn by `generate.py`.
Zero to two components are left off; their footprints show as white outlines. About 70 % of
questions are yes/no ("Is the relay fitted?"), the rest ask for the number missing. One photo
per board. Synthetic, Apache-2.0.

## Metric

Primary: answer accuracy after normalisation (lower case, punctuation dropped, first word
kept, number words read as digits). Secondaries: accuracy on yes/no and on count questions. A
failed or refused item counts as wrong.

## Baseline

`dev-majority-answer`: the dev majority answer for each question kind.

## Changes from the original scenario

A count question type is added beside the yes/no question, since "which is missing" is the
follow-up an operator asks.

## Limits

One board layout with fixed footprints. Real boards have dozens of parts, polarity and
orientation checks, and solder defects.

A benchmark score does not establish fitness for safety, quality release or equipment control.
