# Visual document retrieval: pages in scanned manuals

## Scenario

Maintenance manuals often exist only as scans. A technician types a question, and the model
ranks scanned pages so the right procedure comes first, without a separate OCR step.

## Data

`scanned-instruction-pages-synthetic` v1.0.0: the suite's template work-instruction passages
(12 components, 5 actions, 6 machines) rendered as noisy page images with the suite's bitmap
font, 200 px wide. Each of the 30 dev and 48 test queries comes with 20 candidate pages in
manual order: the exact page (grade 3), three pages for the same action and component on other
machines (grade 2), six for other actions on the same component (grade 1) and ten unrelated
pages. Queries use synonyms of the page wording. Components are split by group. Synthetic,
Apache-2.0.

## Metric

Primary: nDCG@10 with gain equal to the grade. Secondary: reciprocal rank of the grade-3 page.
A failed or refused query scores 0.

## Baseline

`manual-order`: the pages in manual order.

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

Pages use one clean bitmap font and template wording. Real scans have tables, figures, skew and
several languages.

A benchmark score does not establish fitness for safety, quality release or equipment control.
