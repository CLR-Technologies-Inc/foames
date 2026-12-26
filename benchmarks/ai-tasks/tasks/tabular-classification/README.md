# Tabular classification: pass or fail from process data

## Scenario

An injection-molding cell records its settings and conditions for every part. Predicting which
parts will fail final inspection lets quality sample them first. The model returns a failure
probability per part.

## Data

`molding-inspection-synthetic` v1.0.0: 1000 parts from 40 resin lots, with barrel and mold
temperature, hold pressure, cycle time, humidity, resin moisture, cavity and shift. The failure
probability is a fixed nonlinear function of the features (in generate.py), and each label is
drawn from it, so even a perfect model cannot reach PR-AUC 1. About 6.5 % of parts fail in each
split. Lots are split by group (parts of one lot share their resin moisture): 600 dev and 400
test parts. The dev split, with labels, is the training data; a model may be fitted on it.
Synthetic, Apache-2.0.

## Metric

Primary: PR-AUC as average precision, failures as positives, ties broken by item order.
Secondary: ROC AUC and Brier score. A failed item is ranked last and counts as the worst guess
for Brier.

## Baseline

`dev-prevalence`: the dev failure rate for every part (PR-AUC near the test prevalence).

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

The labels come from a known formula; real inspection data has drift and measurement error that
this task leaves out.

A benchmark score does not establish fitness for safety, quality release or equipment control.
