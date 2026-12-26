# Robotics: pick and place in simulation

## Scenario

A robot cell moves parts from an infeed to a fixture. The agent controls a gripper step by step
to pick a part and place it in a target, staying out of a keep-out zone (a guard or a person's
work area). This runs only in a 2D simulation; nothing here commands real equipment.

## Data

`pick-place-layouts-synthetic` v1.0.0: 20 dev and 30 test layouts drawn by `generate.py` in a
100 x 100 mm workspace: gripper start, part, a target circle of 4 mm radius and a rectangular
keep-out zone. Every layout is checked to be solvable by the suite's scripted planner within 60
steps. Each layout is one episode. Synthetic, Apache-2.0.

## Metric

Primary: success rate, the share of episodes that release the part inside the target circle.
Secondaries: collision rate (episodes that enter the keep-out zone, which ends them) and mean
steps (failed episodes count 60). A failed, refused or invalid episode is a failure. Actions are
replayed in the simulation to score them, so scores do not depend on what the agent reports.

## Baseline

`straight-line`: go straight to the part, grip, go straight to the target and release, ignoring
the keep-out zone. It succeeds only when the zone is not in the way.

## Changes from the original scenario

The original scenario asks for simulation only; the task is a small 2D kinematic simulation so
it runs anywhere with the standard library. A physics simulator can replace it behind the same
episode interface.

## Limits

No dynamics, grasp physics, sensing noise or arm kinematics. Success here says nothing about a
real robot's safety, which needs a risk assessment and safeguarding on the real cell.

A benchmark score does not establish fitness for safety, quality release or equipment control.
