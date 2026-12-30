# Text to video: safety procedure clip

## Scenario

Safety training uses short clips that show each step of a procedure. The model makes a clip
from a written list of lockout or restart steps, for a trainer to review before use.

## Data

`safety-procedure-prompts-synthetic` v1.0.0: 12 dev and 24 test prompts written by
`generate.py`: lockout procedures drawn from five generic steps (stop, isolate, padlock, tag,
open guard) and restart procedures drawn from five (close guard, remove tag, remove padlock,
isolator on, start), on machines of four colours. Every lockout keeps stop and isolate, and
every restart keeps close guard, remove padlock, isolator on and start, so each prompt
describes a safe sequence. Dev and test are split by procedure: all four colours of one
procedure fall in the same split (3 dev and 6 test procedures). Each prompt has a reference
clip drawn by the suite's drawing code. The steps are generic and written for this suite.
Synthetic, Apache-2.0.

## Metric

Primary: rubric score (1 to 5) from at least two blinded human raters using `rubric.yaml`
(steps shown, order, clarity, safe practice), with rater agreement reported; see
`text-to-image` for how packets and ratings work. Secondary (automatic): the share of clips with
visible motion. A failed, refused or invalid clip scores the rubric minimum.

## Baseline

`static-clip`: eight identical frames of the running machine. Its clips are rated in the same
blinded packet.

## Changes from the original scenario

Clips are frame folders, as in the other video tasks.

## Limits

A clip that rates well still needs review by the site's safety lead; procedures are site and
machine specific.

A benchmark score does not establish fitness for safety, quality release or equipment control.
