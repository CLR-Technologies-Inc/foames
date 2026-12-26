# Feature extraction: embed work instructions for search

## Scenario

A search box over work instructions finds passages by meaning. The model embeds the query and
each candidate passage; the suite ranks passages by cosine similarity, as a vector index would.

## Data

`work-instruction-search-synthetic` v1.0.0: passages for 12 components, 5 maintenance actions
and 6 machine types, written for this suite. Queries use synonyms ("swap the drive belt" for
"replace the spindle belt"). Each query has a pool of 30 passages: every relevant one, 8 about
the same component but another action, and passages about other components. Relevant means the
same action on the same component (on any machine type). Components are split by group, so test
queries are about components the dev split never shows. 48 dev and 72 test queries.

## Metric

Primary: Recall@10, the share of relevant passages among the 10 nearest to the query by cosine
similarity (ties broken by passage id), averaged over queries. Secondary: MRR. A failed item
scores 0.

## Baseline

`random-vectors`: a random 16-dimensional vector per text, seeded by the text. This is the
chance level.

## Changes from the original scenario

Retrieval runs over a 30-passage pool per query instead of one index of the whole corpus, so
each item is self-contained and can be bootstrapped.

## Limits

English only, short passages, one domain vocabulary.

A benchmark score does not establish fitness for safety, quality release or equipment control.
