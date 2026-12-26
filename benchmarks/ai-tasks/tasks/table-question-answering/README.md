# Table question answering: answer from a production table

## Scenario

A supervisor asks questions of the shift report ("Which machine had the most downtime on the
night shift?"). The model answers from the table alone.

## Data

`shift-tables-synthetic` v1.0.0: 32 tables of 4 machines x 3 shifts with good count, scrap,
downtime minutes and OEE. Seven question types: cell lookup, row sum, column sum, count with a
threshold, arg-max, arg-min and an OEE lookup; answers are computed from the table. Every table
belongs to one split. 60 dev and 100 test questions. Synthetic, Apache-2.0.

## Metric

Primary: answer accuracy. A numeric answer is right within 0.01 or 0.1 % of the value, whichever
is larger, and may be given as a number or as text; a text answer is right when it matches after
SQuAD normalisation. A failed item is wrong.

## Baseline

`first-cell`: the first column of the first row (a machine id).

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

Small, clean tables with no merged cells or units in cells; English questions.

A benchmark score does not establish fitness for safety, quality release or equipment control.
