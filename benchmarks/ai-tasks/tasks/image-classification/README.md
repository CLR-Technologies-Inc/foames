# Image classification: good or defective surface

## Scenario

A camera over the line photographs each machined part. The model decides from a surface patch
whether the part is good or defective, so defective parts can be pulled for review.

## Data

`surface-inspection-synthetic` v1.0.0: 40 dev and 60 test 48 x 48 greyscale patches drawn by
`generate.py`: brushed-metal texture at varying brightness, with one or two scratches, pits or
stains on about a third of the patches. Patches are grouped by coil lot and split by lot.
Synthetic, Apache-2.0.

## Metric

Primary: macro F1 over good and defective. Secondary: accuracy and recall on defective patches
(the share of defects caught). A failed, refused or out-of-list answer counts as wrong.

## Baseline

`majority-class`: every patch gets the label most frequent in dev (good).

## Changes from the original scenario

Defective recall is added as a secondary metric, because a missed defect costs more than a
false alarm on most lines.

## Limits

The images are small and drawn, with three defect types. They check the interface and basic
recognition; a real inspection station needs its own images, lighting and acceptance limits.

A benchmark score does not establish fitness for safety, quality release or equipment control.
