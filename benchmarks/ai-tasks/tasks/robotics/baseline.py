"""Straight line: move straight to the part, grip, move straight to the target and release,
ignoring the keep-out zone."""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("_fat_robot_sim", Path(__file__).with_name("sim.py"))
sim = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sim)

NAME = "straight-line"


def make(dev_items, ctx):
    return lambda item, observation: sim.scripted(observation, avoid=False)
