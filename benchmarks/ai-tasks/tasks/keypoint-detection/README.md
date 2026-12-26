# Keypoint detection: fixture alignment points

## Scenario

Before machining, a camera checks that a fixture plate sits where the program expects it. The
model locates the plate's four datum features, from which offset and rotation follow.

## Data

`fixture-datums-synthetic` v1.0.0: 30 dev and 45 test 64 x 64 colour photos drawn by
`generate.py`. Each shows one fixture plate at random position, size (34 to 50 px wide) and
rotation (up to about 29 degrees) with four distinct markers: a solid circle (datum-a), a cross
(datum-b), a square (datum-c) and a ring (datum-d). The references are the exact marker
centres. Synthetic, Apache-2.0.

## Metric

Primary: PCK@0.1, the share of keypoints within 10 % of the plate width of the reference.
Secondary: mean error in pixels. A missing, failed or refused point misses, and counts as the
image diagonal in the mean error.

## Baseline

`dev-mean-positions`: each keypoint at its mean dev position.

## Changes from the original scenario

The PCK threshold is tied to the plate width, so it scales with the fixture's size in the
image.

## Limits

Markers are distinct and high contrast. Real datum features are holes and edges that look alike
and need the fixture model to tell apart.

A benchmark score does not establish fitness for safety, quality release or equipment control.
