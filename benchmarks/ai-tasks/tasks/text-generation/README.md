# Text generation: shift handover

## Scenario

At shift change the outgoing supervisor hands over what is still open and what the shift lost.
The model drafts that handover from the shift's records.

## Data

`shift-records-synthetic` v1.0.0: for each shift, production counts per machine, 4 to 9
downtime events and 1 to 3 open issues (machine down, quality hold, andon call, overdue
maintenance), each with an id. Lines are split by group. 20 dev and 30 test shifts. Synthetic,
Apache-2.0.

## Metric

Primary: rubric score, 1 to 5, from at least two blinded raters using [rubric.yaml](rubric.yaml)
(completeness, accuracy, clarity, actionability): per item the mean over raters of the mean
over criteria, then the mean over items. Use `foames-ai-tasks blind` to make the rating packet;
the baseline's handovers are in the same packet under blind ids, so raters score both without
knowing which is which. Rater agreement (Krippendorff's alpha, interval) is reported with the
score. Ratings from a model are reported as a model-judge score, never as a human one. Without
ratings the primary score is reported as not measured.

Secondary, automatic: open-issue coverage (share of open issue ids the handover names) and
unsupported claims (numbers and machine ids per handover that the records do not support). A
failed or refused item gets the lowest rubric score and no coverage.

## Baseline

`event-list`: the open issues and downtime events as plain lines.

## Changes from the original scenario

"Unsupported claims counted" is an automatic secondary metric next to the rated rubric score, so
it is measured on every run, with or without raters.

## Limits

The automatic checks see ids and numbers only; wording, tone and priorities are for the raters.

A benchmark score does not establish fitness for safety, quality release or equipment control.
