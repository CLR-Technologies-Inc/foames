# Depth estimation: bin fill depth

## Scenario

A camera above a bin of bulk material (pellets, chips, powder) estimates how full the bin is.
The model returns a depth map from the photo, from which fill level and heap shape follow.

## Data

`bin-fill-depth-synthetic` v1.0.0: 30 dev and 45 test 32 x 32 greyscale photos drawn by
`generate.py`. Each scene is a height field (a fill level plus one to three smooth mounds)
inside a bin rim, rendered with surface shading, inverse-square falloff from a ring light on
the camera and grain texture. The camera sits 1.2 m above the bin floor; one pixel covers 2 cm.
The fill level of each scene is kept in item metadata. Synthetic, Apache-2.0.

## Metric

Primary: absolute relative error, the mean over pixels of |d - d*| / d*, averaged over photos.
Lower is better. Secondary: delta_1, the share of pixels with max(d / d*, d* / d) < 1.25. A
failed, refused or malformed map scores abs_rel 1 and delta_1 0 for its photo.

## Baseline

`dev-mean-depth`: the pixel-wise mean of the dev depth maps.

## Changes from the original scenario

Depth comes back inline as a 32 x 32 array in metres, so no 16-bit image format is needed.

## Limits

The renderer's cues (shading and light falloff) are simple and known. A real bin needs a
calibrated camera and site data; a depth sensor usually serves better than a single photo.

A benchmark score does not establish fitness for safety, quality release or equipment control.
