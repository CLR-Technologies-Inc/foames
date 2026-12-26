# Audio classification: abnormal machine sound

## Scenario

A microphone on a pump or fan listens for faults between maintenance rounds. The model
classifies a two-second recording as normal or as a bearing fault, imbalance or loose part, so
a technician can be sent before the machine fails.

## Data

`machine-sounds-synthetic` v1.0.0: 32 dev and 48 test two-second clips at 8 kHz drawn by
`generate.py`: motor hum with harmonics at a random running speed, plus periodic decaying rings
(bearing fault), amplitude modulation at about half the running frequency (imbalance) or random
rattles (loose part), over light plant background. Half the clips are normal. Clips are grouped
by machine and split by machine. Synthetic, Apache-2.0.

## Metric

Primary: macro F1 over the four classes. Secondaries: accuracy, and abnormal recall (the share
of fault clips given any fault label). A failed, refused or unknown answer counts as wrong.

## Baseline

`majority-class`: every clip gets the class most frequent in dev (normal).

## Changes from the original scenario

The original scenario asks for normal versus abnormal; the task names three fault types and
reports abnormal recall for the two-way question.

## Limits

Each fault has one clean synthetic signature. Real machines mix faults, change speed and sit
beside other loud machines, so a site needs its own labelled recordings.

A benchmark score does not establish fitness for safety, quality release or equipment control.
