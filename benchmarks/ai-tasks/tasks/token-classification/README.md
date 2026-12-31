# Token classification: tag parts, machines and dates

## Scenario

Free-text maintenance and production notes mention parts, machines and dates. Tagging them lets
the notes be linked to the right records. The model labels each token with a BIO tag.

## Data

`shop-notes-ner-synthetic` v1.0.0: 12 sentence templates filled with part numbers in two
formats, machine identifiers in two formats ("CNC-07", "cnc 7") and dates in four formats,
pre-tokenised on spaces. Templates are split by group, so test sentences have forms the dev
split does not show. 60 dev and 90 test notes. Synthetic, Apache-2.0.

## Metric

Primary: entity F1, micro-averaged over exact spans and types read from the BIO tags (an I-
tag that does not continue a span of its type starts a new one). Secondary: entity precision and
recall. A tag list of the wrong length is malformed; a failed item finds no entities.

## Baseline

`all-outside`: every token O. It finds nothing (F1 0) and shows the floor.

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

Three entity types; whitespace tokenisation fixed by the dataset.

A benchmark score does not establish fitness for safety, quality release or equipment control.
