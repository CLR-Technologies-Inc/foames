# Image segmentation: defect area

## Scenario

After a defect is found, quality needs its size: the area of a stain or the length of a
scratch decides rework or scrap. The model marks every defect pixel in the photo.

## Data

`surface-defect-masks-synthetic` v1.0.0: 30 dev and 45 test 48 x 48 greyscale photos drawn by
`generate.py`, each with one or two scratches, pits or stains. The reference mask holds exactly
the pixels each defect was drawn on. Photos are split by coil lot. Synthetic, Apache-2.0.

## Metric

Primary: mean IoU over the two classes (good surface and defect), with intersections and
unions summed over the whole split. Secondary: defect IoU alone. A failed, refused or
wrong-sized mask counts as all background.

## Baseline

`all-background`: an empty mask. It scores well on background IoU and zero on defect IoU, so
read the defect IoU beside the mean.

## Changes from the original scenario

Defect IoU is reported beside mean IoU, because background dominates the pixel count.

## Limits

Defects are drawn with hard edges, so the reference has no ambiguous border pixels. Real
defect edges are fuzzy, and labelers disagree on them.

A benchmark score does not establish fitness for safety, quality release or equipment control.
