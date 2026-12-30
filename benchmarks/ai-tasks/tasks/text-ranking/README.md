# Text ranking: reorder procedure search results

## Scenario

A keyword search over work instructions returns 20 results. The model reorders them so the
procedure the technician needs comes first.

## Data

`procedure-rerank-synthetic` v1.0.0: queries over the suite's work-instruction corpus (12
components, 5 actions, 6 machine types). Each list holds the exact match (grade 3), three
passages with the same action and component on another machine (grade 2), six about the same
component and another action (grade 1) and ten unrelated passages (grade 0), in the order word
overlap with the query puts them. Components are split by group. 48 dev and 72 test lists.
Synthetic, Apache-2.0.

## Metric

Primary: nDCG@10 with linear gain equal to the grade and discount 1/log2(rank + 1), averaged
over queries. Secondary: MRR of the grade-3 result. A failed item scores 0.

## Baseline

`keep-search-order`: the keyword search's own order.

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

English only; one exact match per query.

A benchmark score does not establish fitness for safety, quality release or equipment control.
