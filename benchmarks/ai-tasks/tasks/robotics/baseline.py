# Copyright 2026 CLR Technologies Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0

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
