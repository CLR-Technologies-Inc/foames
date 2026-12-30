# Time series forecasting: daily line throughput

## Scenario

A planner needs the next two weeks of good units per day for each line and product family, to
plan staffing and material. The model forecasts 14 days from the history.

## Data

`line-throughput-synthetic` v1.0.0: 16 series of 140 days with a weekly pattern (low or no
weekend output), a slow trend, multiplicative noise and occasional lost days. Each item is one
series at one forecast origin: dev origins are days 70 and 84, test origins days 112 and 126, so
every dev target day precedes every test target day (split by time). 32 dev and 32 test items.
Synthetic, Apache-2.0.

## Metric

Primary: MASE with season m = 7: the forecast's MAE divided by the in-sample MAE of the 7-day
seasonal naive forecast on the item's history, averaged over items. Lower is better; 1 is the
seasonal naive level. Secondary: MAE in units per day. A failed item is scored as a forecast of
zero units.

## Baseline

`seasonal-naive`: the last seven days of history, repeated.

## Changes from the original scenario

The original scenario names throughput or demand; this task forecasts throughput (good units
per day).

## Limits

Univariate series with no covariates such as planned downtime or orders. Fourteen-day horizon
only.

A benchmark score does not establish fitness for safety, quality release or equipment control.
