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

"""Row locks that serialize farm record checks at any transaction isolation level."""

import frappe

# One lock row covers lots and animal tags. Lots are unique across Crop Season and Livestock Group,
# and an active tag belongs to one group, so saves that check them take turns.
LOCK_ROW = "Livestock Group"


def hold_farm_lock():
	"""Locks the Livestock Group DocType row until the transaction ends.

	A record lock on an existing row holds under READ COMMITTED as well as REPEATABLE READ, unlike a
	gap lock on a value no row holds yet. A second save that checks a lot or a tag waits here until
	the first commits, and its own locking reads then see what the first wrote."""
	frappe.db.get_value("DocType", LOCK_ROW, "name", for_update=True)


class FarmLockedDocument:
	"""Mixin for Crop Season and Livestock Group: a save takes the farm lock before Frappe locks the
	record's own row, so every save locks in one order (farm lock, own row, other farm records) and a
	save that claims this record's lot waits for this save instead of deadlocking with it."""

	def load_from_db(self, *args, **kwargs):
		# A locking load (a REST update reads the record with for_update) locks the record's row, so
		# the farm lock comes first there too.
		if self.flags.for_update:
			hold_farm_lock()
		return super().load_from_db(*args, **kwargs)

	def save(self, *args, **kwargs):
		hold_farm_lock()
		return super().save(*args, **kwargs)
