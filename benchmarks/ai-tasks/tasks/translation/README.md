# Translation: work instructions with a glossary

## Scenario

Work instructions are written in English and used on floors that read German or Spanish. The
translation must use the plant's glossary term for each piece of equipment.

## Data

`work-instruction-translation-synthetic` v1.0.0: nine instruction sentences, each with a German
and a Spanish reference translation written for this suite, filled with ten equipment terms
(torque wrench, conveyor belt, spindle, fixture, gripper, light curtain, nozzle, filter, seal,
emergency stop button). The glossary entry for the sentence's term is given with the input.
Terms are split by group: 4 terms in dev (72 items), 6 in test (108 items).

## Metric

Primary: corpus chrF (character n-grams up to 6, beta 2, whitespace ignored), 0-100, as
sacreBLEU computes it. Secondary: terminology accuracy, the share of required glossary terms
present in the output (case-insensitive, Unicode NFC). A failed item is an empty translation.

## Baseline

`copy-source`: the English sentence unchanged.

## Changes from the original scenario

The original scenario names the translation of work instructions; this task fixes the language
pairs to English into German and Spanish and gives the glossary term with each item.

## Limits

Short sentences, one reference translation each, so chrF penalises valid alternative wordings.

A benchmark score does not establish fitness for safety, quality release or equipment control.
