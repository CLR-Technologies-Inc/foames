# Document question answering: values on material certificates

## Scenario

Goods receiving checks incoming material against its test certificate. The model reads a
scanned certificate and answers a question about one value, such as the heat number or the
tensile strength, so it can be compared with the purchase specification.

## Data

`material-certificates-synthetic` v1.0.0: 32 dev and 48 test certificates in four layouts with
different field labels and order, drawn by `generate.py` as noisy scans with the suite's bitmap
font. All values are invented. Dev and test use different layouts, so field labels in test
(such as RM or CAST NO) are unseen. Synthetic, Apache-2.0.

## Metric

Primary: ANLS, average normalised Levenshtein similarity with threshold 0.5, best over the
accepted answers (for quantities, the number with or without its unit). Secondary: exact match
after case and spacing are ignored. A failed or refused item scores 0.

## Baseline

`dev-most-common-answer`: for each question, the answer seen most often for it in dev.

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

One clean font, one value per line, no tables or stamps. Real certificates mix tables,
handwriting, stamps and several languages.

A benchmark score does not establish fitness for safety, quality release or equipment control.
