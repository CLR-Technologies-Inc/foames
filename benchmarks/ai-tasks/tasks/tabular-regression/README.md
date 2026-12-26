# Tabular regression: predict cycle time

## Scenario

Quoting and scheduling need a cycle time before a job has run. The model predicts the cycle time
of a machining job from its part and job features.

## Data

`machining-cycle-time-synthetic` v1.0.0: 800 jobs for 160 part numbers (five jobs each, with
different tool changes, machine class and batch size). Cycle time follows a fixed formula of
material, feature count, tolerance, stock volume, tool changes, machine class and batch size,
with 6 % multiplicative noise (generate.py). Part numbers are split by group: 500 dev and 300
test jobs. The dev split with its cycle times is the training data. Synthetic, Apache-2.0.

## Metric

Primary: MAE in seconds. Secondary: RMSE. A failed item is scored as a prediction of 0 s.

## Baseline

`dev-median`: the median dev cycle time for every job.

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

One formula generates every job; real cycle times also depend on programming style, fixturing
and operator, which this task leaves out.

A benchmark score does not establish fitness for safety, quality release or equipment control.
