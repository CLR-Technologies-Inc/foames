# Video to video: stabilise line footage

## Scenario

A camera on a vibrating machine frame records the line. Before the footage is reviewed or fed
to a counting model, the model removes the camera shake and keeps the parts' own motion.

## Data

`shaky-line-camera-synthetic` v1.0.0: 16 dev and 24 test clips of eight 32 x 32 frames drawn
by `generate.py`. Each scene is a textured bench with a conveyor and a moving part. The target
crops every frame at a fixed window; the input crops at a window shifted by up to 3 px in x and
y per frame. One clip per scene. Synthetic, Apache-2.0.

## Metric

Primary: SSIM per frame against the steady clip (greyscale, 7 x 7 window), averaged over
frames and clips. Secondary: mean absolute grey-level error. A failed, refused or malformed
clip (wrong frame count or size) is scored as black frames.

## Baseline

`identity`: the shaky clip returned unchanged.

## Changes from the original scenario

Video is a folder of PNG frames with `video.json`, as in the other video tasks.

## Limits

Jitter is pure translation by whole pixels. Real shake adds rotation, blur and rolling-shutter
skew; the frame border lost to stabilisation is part of the target here.

A benchmark score does not establish fitness for safety, quality release or equipment control.
