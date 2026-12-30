# Zero-shot object detection: unseen tools and parts

## Scenario

A kitting station receives parts the vision system has never been trained on. Given a bench
photo and the names of the part types to find, the model boxes each one.

## Data

`bench-parts-unseen-synthetic` v1.0.0: 30 dev and 45 test 64 x 64 colour photos drawn by
`generate.py`, each with one to three parts that do not overlap. Dev uses washers, hex nuts,
brackets, gears and shafts; test uses plates, spring clips, flanges, T-slot blocks and pulleys.
Each item's query list holds the types present plus distractor types that are absent. Each
reference box is the tight bounding box of the part's drawn pixels. Synthetic, Apache-2.0.

## Metric

Primary: COCO-style mAP@[.50:.95] over the test types (see `object-detection`). Secondary: AP
at IoU 0.50. Boxes for absent queried types count as false positives. A failed or refused image
has no detections.

## Baseline

`whole-image-box`: one box covering the whole photo for every queried type, score 0.5.

## Changes from the original scenario

The scenario names tools and parts; the data uses parts only, drawn as simple shapes.

## Limits

Simple flat shapes on a plain bench. Real kitting photos have shadows, occlusion and
reflective metal.

A benchmark score does not establish fitness for safety, quality release or equipment control.
