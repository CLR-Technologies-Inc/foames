# Image to image: normalise inspection lighting

## Scenario

An inspection station's lamp drifts, or a part sits off-centre in the light. Before the defect
check runs, the model corrects the photo to the station's evenly lit reference look, so the
check sees the same brightness everywhere.

## Data

`inspection-lighting-synthetic` v1.0.0: 24 dev and 36 test pairs drawn by `generate.py`. The
target is a 48 x 48 brushed-metal surface with zero to two defects at a fixed mean brightness;
the input is the same surface re-lit with a random side-light gradient, vignetting and a gamma
shift. Pairs are split by coil lot. Synthetic, Apache-2.0.

## Metric

Primary: SSIM against the target (greyscale, 7 x 7 uniform window, scikit-image defaults),
averaged over photos. Secondary: mean absolute grey-level error. A failed, refused or
wrong-sized output is scored as a black image.

## Baseline

`identity`: the input returned unchanged. SSIM is partly insensitive to smooth brightness
changes, so identity scores fairly high on it; read the grey-level error beside it.

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

The lighting model is smooth and global. Real stations add glare, shadows from fixtures and
colour casts. A model that "corrects" a real defect away can score well on SSIM, so check
defect visibility separately before use.

A benchmark score does not establish fitness for safety, quality release or equipment control.
