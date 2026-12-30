# Object detection: surface defects

## Scenario

An inspection camera photographs a machined surface. The model boxes every scratch, pit and
stain, so defects can be counted, located and traced back to the operation that caused them.

## Data

`surface-defect-boxes-synthetic` v1.0.0: 40 dev and 60 test 64 x 64 greyscale photos drawn by
`generate.py`, each with zero to three defects. Each reference box is the tight bounding box of
the defect's drawn pixels. Photos are grouped by coil lot and split by lot. Synthetic,
Apache-2.0.

## Metric

Primary: COCO-style mAP@[.50:.95]: 101-point interpolated AP per class at IoU thresholds 0.50
to 0.95 in steps of 0.05, averaged over thresholds and classes. Detections are matched in each
image greedily by score. Secondary: AP at IoU 0.50. A failed or refused image has no
detections, so its defects count as missed.

## Baseline

`dev-mean-boxes`: one box per class at that class's mean dev box, scored by how often the
class appears in a dev image.

## Changes from the original scenario

AP@.50 is added as a secondary metric, since small defects give large IoU swings for a pixel of
box error.

## Limits

Defects are drawn on a uniform texture at one scale. Real inspection images vary in
reflections, part geometry and defect size, and the acceptance criteria are site-specific.

A benchmark score does not establish fitness for safety, quality release or equipment control.
