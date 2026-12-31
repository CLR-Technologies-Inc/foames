# Image to video: run the conveyor

## Scenario

Line displays and training material use short loops of equipment running. The model turns a
still photo of a conveyor into a clip of the belt moving, with parts travelling in the
direction the belt markings show.

## Data

`conveyor-stills-synthetic` v1.0.0: 8 dev and 24 test drawings written by `generate.py`, each
a conveyor belt carrying one or two parts with yellow chevrons showing the belt direction
(left or right), and an eight-frame reference clip of the belt running at 3 px per frame (the
mock oracle's answer and an example for raters). Synthetic, Apache-2.0.

## Metric

Primary: rubric score (1 to 5) from at least two blinded human raters using `rubric.yaml`
(faithful, direction, consistency, no artifacts), with rater agreement reported; see
`text-to-image` for how packets and ratings work. Secondaries (automatic): mean SSIM of the
first frame against the input photo, and the share of clips with visible motion. A failed,
refused or invalid clip scores the rubric minimum and zero on both secondaries.

## Baseline

`still-clip`: the photo repeated for eight frames. It scores 1.0 on first-frame SSIM and 0 on
motion, which shows why neither secondary stands in for the rubric.

## Changes from the original scenario

The original scenario lists a human rubric for this task; the two automatic checks are added as
cheap secondaries. Clips are 64 x 64 frame folders.

## Limits

Belt motion is the only kind of motion. Real line footage has people, lighting changes and
camera shake.

A benchmark score does not establish fitness for safety, quality release or equipment control.
