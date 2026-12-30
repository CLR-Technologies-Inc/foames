# Sentence similarity: match duplicate defect descriptions

## Scenario

Quality engineers merge defect reports that describe the same problem. The model scores how
similar two reports are; reports above a threshold become one case.

## Data

`defect-report-pairs-synthetic` v1.0.0: pairs built from 8 defects with paraphrases, 6 locations
and 15 parts in 5 families. Grade 5: same defect, location and part in the same defect wording;
4: same, other wording; 3: same defect and part, other location; 2: same defect, other part;
1: a related defect (scratch and dent, crack and porosity ...) at the same spot; 0: unrelated.
Part families are split by group. 80 dev and 120 test pairs. Synthetic, Apache-2.0.

## Metric

Primary: Spearman's rho between predicted scores and grades over the split (ties at average
rank). Secondary: Pearson correlation. A failed pair gets the lowest score, so failures pull the
correlation down instead of leaving the sample.

## Baseline

`token-jaccard`: shared words over all words of the two reports.

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

The grades come from the construction of each pair, not from people. English only.

A benchmark score does not establish fitness for safety, quality release or equipment control.
