# Text to audio: alert sounds

## Scenario

Line alarm panels play a distinct sound per event. The model makes an alert sound from a short
brief that sets the event, the pattern (beeps, a rising tone or a two-tone chime), the pitch
and the length.

## Data

`alert-sound-briefs-synthetic` v1.0.0: 8 dev and 16 test briefs written by `generate.py`. Each
names one of eight plant-floor events and one of three patterns with a pitch (low, medium,
high) and a length (1 to 2.5 s), and comes with a reference sound from the suite's tone
generator (the mock oracle's answer and an example for raters). Every event and pattern pair
appears once, so dev and test share no brief. Synthetic tones, Apache-2.0.

## Metric

Primary: rubric score (1 to 5) from at least two blinded human raters using `rubric.yaml`
(pattern, pitch and length, audibility, clean), with rater agreement reported; see
`text-to-image` for how packets and ratings work. Secondaries (automatic): mean absolute
length error in seconds, and the share of sounds with the brief's number of separate loud
segments (beeps, chime repeats, or one for a rising tone), found from a 20 ms RMS envelope. A
failed, refused or invalid sound scores the rubric minimum, a length error equal to the
requested length, and a wrong count.

## Baseline

`single-beep`: one 0.5 s beep at 880 Hz.

## Changes from the original scenario

The original scenario lists a human rubric; length error and segment count are added as cheap
automatic secondaries.

## Limits

Simple tonal alerts. Real alarm design also follows site rules for priority, loudness over
ambient noise and accessibility, which a site checks on its own panels.

A benchmark score does not establish fitness for safety, quality release or equipment control.
