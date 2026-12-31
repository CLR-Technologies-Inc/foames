# Text to image: illustrate a work instruction

## Scenario

Work instructions are clearer with a picture for each step. The model draws the step from a
short prompt: which part, what colour, where on the fixture, and an arrow to it.

## Data

`instruction-illustration-prompts-synthetic` v1.0.0: 16 dev and 24 test prompts written by
`generate.py`, each naming one of ten part types, a colour and a place on a grey fixture plate,
with a reference drawing made by the suite's drawing code (used as the mock oracle's answer
and as an example for raters). Synthetic, Apache-2.0.

## Metric

Primary: rubric score (1 to 5), the mean over items of the mean over criteria and raters, from
at least two blinded human raters using `rubric.yaml` (objects, attributes, clarity, no
misleading content). Rater agreement (Krippendorff's alpha, interval) is reported. Without two
complete human ratings per item the primary is "not measured"; ratings from a model are
labelled as a model judge. Make a blinded packet with `foames-ai-tasks blind`, and score with
`foames-ai-tasks score --ratings`. Secondary (automatic): the share of images where at least 1
% of pixels are near the named colour. A failed, refused or invalid image scores the rubric
minimum.

## Baseline

`blank-plate`: the plate with no part or arrow. Its images go into the same blinded packet, so
raters score it beside the model.

## Changes from the original scenario

The automatic colour check is added as a cheap secondary, labelled as such; it is not a
substitute for the rubric.

## Limits

Simple prompts with one part. Real instruction graphics need exact geometry, tool callouts and
company style.

A benchmark score does not establish fitness for safety, quality release or equipment control.
