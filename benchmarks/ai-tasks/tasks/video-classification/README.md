# Video classification: conveyor cell state

## Scenario

A camera watches a conveyor cell. The model reads a two-second clip and reports whether the
cell is running, idle (belt moving with no parts), jammed or stopped, so state can be logged
where the controller does not report it.

## Data

`conveyor-cell-states-synthetic` v1.0.0: 32 dev and 48 test clips of eight 32 x 32 frames at
4 frames per second, drawn by `generate.py`. The state shows in belt and part motion and in the
stack light (green, blinking amber, red). Running is the most common state. Clips are grouped
by cell and split by cell. Synthetic, Apache-2.0.

## Metric

Primary: macro F1 over the four states. Secondary: accuracy. A failed, refused or unknown
answer counts as wrong.

## Baseline

`majority-class`: every clip gets the state most frequent in dev.

## Changes from the original scenario

Video is supplied as a folder of PNG frames with a `video.json` frame rate, so no video codec
is needed. Adapters may re-encode frames for their model.

## Limits

Running and idle differ only by motion, and jammed only by the light and part pile. Real cells
have more states and cameras see more clutter.

A benchmark score does not establish fitness for safety, quality release or equipment control.
