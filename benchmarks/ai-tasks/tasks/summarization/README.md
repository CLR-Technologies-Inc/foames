# Summarization: a shift's downtime log

## Scenario

At the end of a shift a supervisor wants the downtime log in four sentences. The model writes
the summary; the scorer checks that it carries the key facts and counts what it invents.

## Data

`downtime-logs-synthetic` v1.0.0: logs of 6 to 14 stops (start time, machine, reason,
minutes) on five invented lines. For each log the scorer knows five key facts: total downtime
minutes, number of stops, the reason with the most minutes, the machine with the most minutes,
and the length of the longest stop. Lines are split by group. 30 dev and 50 test logs.
Synthetic, Apache-2.0.

## Metric

Primary: fact coverage, the share of the five key facts the summary states (numbers as digits,
or as words up to twelve; machines as "CNC-03" or "CNC 3", upper case; the reason by name),
averaged over logs. Secondary: unsupported claims, the numbers and machine identifiers in the
summary that are neither in the log nor among the values derived from it (totals per machine
and per reason, counts, maxima), averaged per summary. A failed item covers nothing.

## Baseline

`lead-3`: the first three log entries written out as sentences.

## Changes from the original scenario

Fact coverage is computed by a fixed checklist rather than by raters, because each fact has one
checkable value. The checklist is in scorer.py.

## Limits

The claim check sees numbers and machine identifiers only. A wrong reason or a misleading
sentence without a number is not counted as unsupported.

A benchmark score does not establish fitness for safety, quality release or equipment control.
