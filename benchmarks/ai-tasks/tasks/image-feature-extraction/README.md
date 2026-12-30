# Image feature extraction: visually similar defects

## Scenario

A quality engineer finds a new defect and wants past cases that look like it. The model embeds
defect photos so a gallery can be searched by cosine similarity.

## Data

`defect-similarity-synthetic` v1.0.0: six visual families (horizontal and vertical scratches,
single pits and pit clusters, light and dark stains) on brushed-metal texture, drawn by
`generate.py` at 40 x 40 pixels. Each split has its own 36-photo gallery, six per family, and
its own queries: 24 in dev, 36 in test. A gallery photo is relevant to a query when it shows the
same family. Synthetic, Apache-2.0.

## Metric

Primary: Recall@10, the share of the six same-family photos among the ten nearest gallery
photos, averaged over queries. Secondary: mean reciprocal rank of the first same-family photo.
A failed or refused query scores 0 on both.

## Baseline

`random-vectors`: a random vector seeded by each photo's bytes, which gives chance-level
search (about 10 / 36 of the relevant photos in the top ten).

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

Families differ in a few clear ways. Real defect search needs embeddings that ignore part
geometry, lighting and background, which this data does not vary much.

A benchmark score does not establish fitness for safety, quality release or equipment control.
