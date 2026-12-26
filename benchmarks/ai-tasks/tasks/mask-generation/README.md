# Mask generation: part from a point prompt

## Scenario

A robot cell or a labelling tool needs the outline of one part on a tray. The user (or the
pick planner) gives one point on the part, and the model returns the part's full mask.

## Data

`tray-part-masks-synthetic` v1.0.0: 30 dev and 45 test 48 x 48 colour photos drawn by
`generate.py`, each with two to four non-overlapping parts of ten types. The prompt is the
target part's mask pixel nearest its centroid; the reference is exactly the pixels the part was
drawn on (holes excluded). One photo per tray. Synthetic, Apache-2.0.

## Metric

Primary: mean over prompts of IoU between predicted and reference masks. Secondary: share of
prompts with IoU of at least 0.5. A failed, refused or wrong-sized mask scores IoU 0.

## Baseline

`fixed-disk`: a disk around the prompt point with the mean dev part area.

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

Parts never touch, so the boundary between neighbouring parts is never in question, unlike a
real bin.

A benchmark score does not establish fitness for safety, quality release or equipment control.
