# Graph machine learning: links in a part and process network

## Scenario

A plant's routing data has gaps: parts without a material, operations without an assigned
machine. The model predicts the missing links from the rest of the graph, so planners can
review likely completions instead of starting from nothing.

## Data

`plant-process-graphs-synthetic` v1.0.0: two invented plants (dev and test), each a graph of
parts, operations, machines and materials, drawn by `generate.py`. Parts belong to six families
(brackets, shafts, housings, gears, covers, gaskets) whose material and routing hold with 90 %
probability; some parts have an extra operation. Each plant hides some links: 30 in dev and 45
in test. Every item gives the known graph, a query (head, relation) and the candidate tails,
with the query's other true tails removed (the filtered setting). Part names hint at the family
("ribbed bracket"). Synthetic, Apache-2.0.

## Metric

Primary: filtered mean reciprocal rank of the held-out tail. Secondaries: Hits@1 and Hits@3. A
failed, refused or incomplete ranking scores 0.

## Baseline

`degree`: candidates ranked by how many known links of the same relation point at them.

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

Six clean families and three relations. Real routing graphs have revisions, alternates and
site-specific machine capabilities.

A benchmark score does not establish fitness for safety, quality release or equipment control.
