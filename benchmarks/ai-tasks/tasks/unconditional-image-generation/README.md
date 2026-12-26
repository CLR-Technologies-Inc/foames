# Unconditional image generation: surface texture samples

## Scenario

Inspection models need many examples of good surface finishes. A generator that produces
realistic texture patches fills out training and test sets. Each item asks for one new
sample, and the set of samples is compared with reference finishes.

## Data

`surface-finishes-synthetic` v1.0.0: 32 dev and 48 test 32 x 32 greyscale patches drawn by
`generate.py`, in equal numbers of four finishes: brushed, bead-blasted, knurled and ground.
The test patches are the reference distribution. Synthetic, Apache-2.0.

## Metric

Primary: KID, the unbiased squared maximum mean discrepancy with a cubic polynomial kernel
between the generated and reference sets. Lower is better; values near zero (or slightly
negative, as an unbiased estimate can be) mean the sets match. Secondary: the distance between
the two sets' mean feature vectors. Confidence intervals use 200 bootstrap resamples. A failed,
refused or wrong-sized sample counts as a black patch.

## Baseline

`dev-mean-image`: every sample is the pixel-wise mean of the dev patches (a smooth grey patch).

## Changes from the original scenario

KID normally uses Inception-v3 features. The suite ships no model weights, so it uses a fixed
14-number texture feature map (level, contrast, directional gradient energy,
autocorrelation at three lags in two directions, local variance), defined in
`scenes.texture_features`. Scores are comparable within this suite, not with published KID
values.

## Limits

Four procedural finishes. The feature map captures texture statistics, not defects or part
geometry, and a generator that copies its training data can score well.

A benchmark score does not establish fitness for safety, quality release or equipment control.
