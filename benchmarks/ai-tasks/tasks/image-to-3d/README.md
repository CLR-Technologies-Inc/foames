# Image to 3D: reconstruct a part from views

## Scenario

A replacement fixture part has no CAD model. Depth views from a simple scanning rig (top,
front and side) are available, and the model reconstructs the part's 3D shape from them.

## Data

`part-depth-views-synthetic` v1.0.0: 16 dev and 24 test parts drawn by `generate.py`: blocks
with a bore, spacers, blocks with a cylindrical boss and stepped blocks. Each part is rendered
analytically as three 64 x 64 depth images covering a 64 mm cube at 1 mm per pixel (pixel 0 =
no surface, brighter = nearer; the exact encoding is in `task.yaml`), and sampled on its
surface about every 2.5 mm for the reference. Synthetic, Apache-2.0.

## Metric

Primary: symmetric Chamfer distance in millimetres (mean nearest-point distance from
prediction to reference plus reference to prediction), capped at 50 mm per part. Both clouds
are thinned the same way to at most 1500 points; meshes contribute vertices and face samples.
Secondary: F-score at 2 mm. A failed, refused or unreadable model scores the cap.

## Baseline

`dev-mean-box`: a box with the mean dev extents, centred on the axes and standing on z = 0.

## Changes from the original scenario

The original scenario names photos; the views here are depth images, which a structured-light or
stereo rig provides and which keep the task free of camera calibration. Photos can be added
as a second input set later.

## Limits

Four part families built from boxes and cylinders, with no hidden cavities. Real parts have
undercuts and fine features that three views do not show.

A benchmark score does not establish fitness for safety, quality release or equipment control.
