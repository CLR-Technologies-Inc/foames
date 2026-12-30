# Image-text to image: mark up a part from instructions

## Scenario

Work instructions and quality reports point at the right part on a photo. Given a photo and an
instruction such as "Draw a red box around the flange", the model returns the marked-up photo
with everything else left as it was.

## Data

`part-markup-synthetic` v1.0.0: 30 dev and 45 test 64 x 64 bench photos drawn by `generate.py`,
each with two parts of different types in non-red colours. The instruction names one part; its
tight bounding box is kept for scoring, with an example edit (a red outline 2 px outside the
box). One photo per bench. Synthetic, Apache-2.0.

## Metric

Primary: edit success rate. An edit succeeds when all three hold: at least 12 red pixels (R >=
180, G <= 90, B <= 90) lie in the target zone (the part's box grown by 4 px); at least 80 % of
red pixels lie in that zone; and the mean absolute change of non-red pixels outside the zone is
at most 6 grey levels. Secondary: that mean change (preservation error). A failed, refused or
wrong-sized output fails and counts as a change of 255.

## Baseline

`identity`: the photo returned unchanged, which never succeeds.

## Changes from the original scenario

Edit success is checked automatically from the target box instead of by raters, which makes it
cheap and repeatable. Circles, arrows and boxes all pass if they are red and sit around the
part.

## Limits

One edit type (red markup) on clean photos. Edits such as removing a background or redrawing a
part need other checks.

A benchmark score does not establish fitness for safety, quality release or equipment control.
