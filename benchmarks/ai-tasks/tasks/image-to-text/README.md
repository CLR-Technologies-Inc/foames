# Image to text: part labels and nameplates

## Scenario

Operators photograph part labels and equipment nameplates to log part numbers, serial numbers
and ratings. The model reads the printed text so it can be recorded without retyping.

## Data

`labels-nameplates-synthetic` v1.0.0: 30 dev and 45 test labels with three printed lines each,
in six layouts (part labels, lot labels, motor and drive nameplates, tool and valve tags), drawn
by `generate.py` with the suite's 5 x 7 bitmap font and varying pixel noise. Dev and test use
different layouts. All numbers are invented. Synthetic, Apache-2.0.

## Metric

Primary: character error rate (CER): total edit distance over total reference characters, on
upper-cased text with runs of spaces and newlines collapsed to one space. Lower is better.
Secondary: line accuracy, the share of printed lines read exactly in the right position. A
failed or refused item counts as empty output (every character missed).

## Baseline

`dev-most-common-text`: every label is read as the dev label text with the lowest total edit
distance to the other dev texts.

## Changes from the original scenario

Line accuracy is added, since a single wrong character in a serial number makes the record
wrong.

## Limits

One bitmap font, upper case, no perspective or glare. Real labels are curved, worn and printed
in many fonts.

A benchmark score does not establish fitness for safety, quality release or equipment control.
