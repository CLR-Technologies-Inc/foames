# Any to any: shift handover pack

## Scenario

At shift change the outgoing lead gathers a typed downtime log, a photo of a defect found on
the line and a voice note from an operator. The model turns these three inputs into two
outputs: a written handover report and the photo with the defect marked in red.

## Data

`shift-handover-packs-synthetic` v1.0.0: 6 dev and 18 test packs written by `generate.py`.
Each has a downtime log of two to four events, a 64 x 64 greyscale surface photo with one
scratch, pit or stain, and a template operator note spoken by the voice chosen at generation
time over light machine noise (12 to 20 dB SNR). Each pack has a reference report and marked
photo (the mock oracle's answer and an example for raters). Dev and test are split by the
machine type named in the spoken note. Synthetic voices only; Apache-2.0.

With the default surrogate voice (tones), results are marked unpublishable, as in the other
speech tasks; generate with `--voice cmd:<tts>` for a publishable run.

## Metric

Primary: rubric score (1 to 5) over five criteria from at least two blinded human raters
using `rubric.yaml`. Each criterion names its output type, and the result also reports the
rubric score per output type (`rubric_score_by_output`: report and image). Rater agreement is
reported; see `text-to-image` for how packets and ratings work. Secondaries (automatic): event
coverage (share of log and note events whose machine and number, and minutes or reason,
appear in the report) and defect-marked rate (at least 8 red pixels, 80 % of them within 6 px
of the defect box). A failed, refused or invalid output scores the rubric minimum and zero on
both secondaries.

## Baseline

`copy-log`: the typed log returned as the report and the photo returned unmarked. Its event
coverage is high because the log already names the events; it misses the spoken note and
never marks the defect, which the rubric and the defect-marked rate show.

## Changes from the original scenario

The original scenario's "rubric per output type" is implemented as one rubric whose criteria
name their output type, with the primary over all criteria and a per-type breakdown beside it.
Two automatic checks are added as cheap secondaries.

## Limits

Two output types and short template inputs. Real handovers include more media, free speech
and site-specific forms.

A benchmark score does not establish fitness for safety, quality release or equipment control.
