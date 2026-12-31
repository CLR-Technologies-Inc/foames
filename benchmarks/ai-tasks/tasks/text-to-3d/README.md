# Text to 3D: simple fixture shapes

## Scenario

A tooling engineer types a quick description of a fixture block or spacer and wants a model to
start from. The model returns a 3D shape whose main dimensions match the description.

## Data

`fixture-part-prompts-synthetic` v1.0.0: 20 dev and 30 test one-sentence descriptions written
by `generate.py`: rectangular blocks with a central through hole, or round spacers with a
bore, with random dimensions in millimetres. Each item keeps the dimensions and an example
point model. Synthetic, Apache-2.0.

## Metric

Primary: dimensional score, the share of four checks passed, averaged over parts. The checks
are the X, Y and Z extents of the model's bounding box and the bore diameter, each within 1 mm
or 3 % of nominal, whichever is larger. The bore is measured from points at mid-height inside
80 % of the outline, around the bounding-box centre. Secondary: share of parts passing all four
checks. A failed, refused or unreadable model scores 0. Models come as `.obj` meshes (vertices
plus samples on each face) or `.xyz` point files, in millimetres with Z up.

## Baseline

`dev-mean-box`: a solid box with the mean dev extents and no bore.

## Changes from the original scenario

The original scenario calls for a dimensional rubric score. Here the rubric is checked
automatically from the geometry, so no raters are needed and scores are exactly repeatable.

## Limits

Two shape families and four dimensions. The checks do not test wall thickness, fillets,
tolerances or whether a mesh is watertight and printable.

A benchmark score does not establish fitness for safety, quality release or equipment control.
