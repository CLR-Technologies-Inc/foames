# Video-text to text: skipped assembly step

## Scenario

A camera records each assembly. The model compares the clip with the work instruction and
reports which step was skipped, so the unit can be stopped before it moves on.

## Data

`assembly-steps-synthetic` v1.0.0: 30 dev and 45 test clips drawn by `generate.py`. Each clip
shows a board gaining one of five components per frame (one frame per completed step, at 1
frame per second) in an instruction order that changes per clip. In three of four clips one
step was skipped: it leaves no frame and its component never appears. One clip per board.
Synthetic, Apache-2.0.

## Metric

Primary: answer accuracy (the skipped step exactly as listed, or none). Secondary: F1 of
flagging a clip as having a skipped step, whichever step is named. A failed, refused or
unlisted answer counts as wrong.

## Baseline

`dev-majority-answer`: none if most dev clips have no skip, otherwise the instruction position
skipped most often in dev.

## Changes from the original scenario

The clip has one frame per completed step rather than continuous video, which keeps the data
small; adapters may interpolate frames for models that need a higher rate.

## Limits

Steps add one visible component each. Real steps also include fastening, testing and hidden
work that a camera cannot see.

A benchmark score does not establish fitness for safety, quality release or equipment control.
