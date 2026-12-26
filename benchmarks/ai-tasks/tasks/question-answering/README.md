# Question answering: find a setting in a procedure

## Scenario

A technician asks for one setting of a work procedure ("What torque is specified for the clamp
bolts?"). The model answers with the value and unit the procedure states.

## Data

`procedure-settings-synthetic` v1.0.0: 30 procedures for six process types (molding, assembly,
machining, curing, welding, packaging), each with four or five numeric settings of the same form
and filler steps. 36 dev and 74 test questions. Whole procedures are assigned to one split.
Synthetic, Apache-2.0; the procedures are written for this suite and copy no manual or standard.

## Metric

Primary: SQuAD token F1 against the accepted answers (the value with its unit, or the bare
value), best over answers, averaged over questions. Secondary: exact match after SQuAD
normalisation. A failed or refused item scores 0.

## Baseline

`first-setting`: the first number and unit in the procedure.

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

Answers are short spans of English text. The task tests locating the right step among similar
ones; it does not test unit conversion or procedures that state a setting only in a table.

A benchmark score does not establish fitness for safety, quality release or equipment control.
