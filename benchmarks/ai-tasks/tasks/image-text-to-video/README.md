# Image and text to video: animate an assembly step

## Scenario

Assembly work instructions are easier to follow with a short animation per step. The model
takes a photo of the board and a written instruction and makes a clip of the named component
being brought in from the stated edge and seated on its footprint.

## Data

`assembly-step-animation-synthetic` v1.0.0: 6 dev and 14 test items written by `generate.py`.
Each is a drawing of a circuit board with an empty footprint for one of five components, an
instruction naming the component and the edge it comes from, and an eight-frame reference clip
(the mock oracle's answer and an example for raters). Every component and edge pair appears
exactly once, so dev and test share no instruction. Other footprints may also be empty, so the
model has to pick the right one. Synthetic, Apache-2.0.

## Metric

Primary: rubric score (1 to 5) from at least two blinded human raters using `rubric.yaml`
(right component, right place, board unchanged, clarity), with rater agreement reported; see
`text-to-image` for how packets and ratings work. Secondaries (automatic): mean SSIM of the
first frame against the input photo, and the share of clips whose target footprint changes by
at least 20 levels (largest colour-channel change, averaged over the footprint) between the
first and last frame. A failed, refused or invalid clip scores the rubric minimum and zero on
both secondaries.

## Baseline

`still-clip`: the photo repeated for eight frames.

## Changes from the original scenario

The original scenario, "animate an assembly step", calls for a human rubric; the two
automatic checks are added as cheap secondaries.

## Limits

Five component types on one board layout, moving in straight lines. Real assembly steps
involve orientation, fasteners and hand positions.

A benchmark score does not establish fitness for safety, quality release or equipment control.
