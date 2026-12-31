# Zero-shot classification: unseen defect categories

## Scenario

A plant adds defect categories over time. The model assigns a defect description to a category
it has seen only as a name and a one-line definition.

## Data

`defect-categories-zero-shot-synthetic` v1.0.0: symptom descriptions that do not name the
category, for 12 categories. The dev split uses 5 categories (scratch, dent, burr, porosity,
crack) and the test split the 7 others (delamination, flash, sink mark, weld spatter,
corrosion, misalignment, contamination), so no test category has a labeled example anywhere in
the data. The candidate list is shuffled per item. 60 dev and 105 test descriptions. Synthetic,
Apache-2.0.

## Metric

Primary: macro F1 over the split's categories. Secondary: accuracy. An answer outside the
candidate list is malformed; a failed item counts as wrong.

## Baseline

`first-category`: the first candidate in the shuffled list, which is chance level.

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

English symptom descriptions; one correct category per description.

A benchmark score does not establish fitness for safety, quality release or equipment control.
