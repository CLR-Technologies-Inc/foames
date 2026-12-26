# Fill-mask: predict a missing process term

## Scenario

Search, spell-checking and form helpers suggest the process word a technician is about to type.
The model fills one masked word in a process sentence with up to five candidates.

## Data

`process-term-cloze-synthetic` v1.0.0: 30 sentences about molding, machining, welding, coating
and assembly, each with one intended term, each shown with five different prefixes. Processes
are split by group, so the test terms come from processes the dev split does not cover. 60 dev
and 90 test items. Synthetic, Apache-2.0.

## Metric

Primary: top-5 accuracy, the share of items whose term is among the first five candidates after
lower-casing and trimming punctuation. Secondary: top-1 accuracy. More than five candidates is
malformed. A failed item is a miss.

## Baseline

`frequent-terms`: the five terms most frequent in the dev split. Because the processes differ,
this baseline scores near zero on test, which is the point of the comparison.

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

One-word terms; English; the masked word is unambiguous only within manufacturing usage.

A benchmark score does not establish fitness for safety, quality release or equipment control.
