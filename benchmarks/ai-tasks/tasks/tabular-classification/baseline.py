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

"""Dev prevalence: every part gets the failure rate of the dev split."""

NAME = "dev-prevalence"


def make(dev_items, ctx):
	rate = sum(i.reference["fail"] for i in dev_items) / len(dev_items)
	return lambda item, out_dir: {"fail_probability": rate}
