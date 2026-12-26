# Reinforcement learning: sequence jobs in a simulated cell

## Scenario

Jobs queue at a bottleneck machine. Changing part family costs a setup, and late jobs cost
more the more important they are. An agent decides which job runs next, step by step, in a
simulation; nothing here touches a real machine.

## Data

`job-sequencing-cell-synthetic` v1.0.0: 20 dev and 30 test problems drawn by `generate.py`,
each with seven jobs (family A, B or C, 10 to 60 minutes, a due time and a weight of 1 to 3) and
a 10, 15 or 20 minute setup on family change. Each problem is one episode. The optimal order
and return are found by enumerating all 5040 orders. Synthetic, Apache-2.0.

## Metric

Primary: mean return over episodes, where return is minus the total weighted tardiness in
weighted minutes (0 is best). Secondaries: mean regret against the optimal order, and mean gain
over the earliest-due-date dispatch rule. A failed, refused or invalid episode (a job that is
not waiting, or jobs left unscheduled) scores the return of running jobs latest-due-first.

## Baseline

`earliest-due-date`: the dispatch rule that always runs the waiting job due soonest. The
original scenario asks for mean return against a dispatch rule, so this rule is the baseline,
and the gain over it is reported for every run.

## Changes from the original scenario

Regret against the enumerated optimum is added, so scores can be read against the best
achievable return.

## Limits

One machine, seven jobs, known processing times. Real cells have many machines, uncertain
times, breakdowns and rush orders; a policy that wins here needs testing in a full simulation
before it advises anyone.

A benchmark score does not establish fitness for safety, quality release or equipment control.
