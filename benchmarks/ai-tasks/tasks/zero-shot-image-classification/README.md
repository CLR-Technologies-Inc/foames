# Zero-shot image classification: unseen part types

## Scenario

A new product brings part types the inspection model was never shown. Given a photo and the
candidate part names, the model picks the right name without examples of those types.

## Data

`unseen-part-types-synthetic` v1.0.0: 40 dev photos of washers, hex nuts, brackets, gears and
shafts, and 60 test photos of plates, spring clips, flanges, T-slot blocks and pulleys, drawn
by `generate.py` at random colour, size, position and rotation on a dark background. Dev and
test share no part type. Synthetic, Apache-2.0.

## Metric

Primary: macro F1 over the five test types. Secondary: accuracy. A failed, refused or
out-of-list answer counts as wrong.

## Baseline

`first-label`: every photo gets the first candidate name in the alphabetical list.

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

Ten simple drawn shapes stand in for real parts. The task checks that a model can use names it
was not tuned on; recognising real parts needs real photos.

A benchmark score does not establish fitness for safety, quality release or equipment control.
