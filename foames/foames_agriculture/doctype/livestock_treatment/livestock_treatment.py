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

"""One veterinary treatment of an animal or a whole livestock group, with the dates its milk and meat may
enter the food chain again."""

import frappe
from frappe import _
from frappe.model.document import Document

from foames.foames_agriculture import safety
from foames.foames_agriculture.locks import hold_farm_lock


class LivestockTreatment(Document):
	"""A treatment given to one tagged animal or to a whole group, with its withdrawal dates."""

	def validate(self):
		"""Checks the treatment and fills its milk and meat withdrawal dates."""
		group = frappe.get_doc("Livestock Group", self.livestock_group)
		group.check_permission("read")
		self.set("animal_tag", (self.animal_tag or "").strip())
		self.set("product_name", (self.product_name or "").strip())
		errors = safety.treatment_errors(self.as_dict(), [a.tag_id for a in group.animals])
		if errors:
			frappe.throw("<br>".join(errors), title=_("Check the treatment"))
		self.set("milk_until", safety.after_days(self.treated_on, self.milk_withdrawal_days))
		self.set("meat_until", safety.after_days(self.treated_on, self.meat_withdrawal_days))

	def on_update(self):
		"""Moves the group's and its animals' withdrawal dates to follow the group's treatments."""
		refresh_withdrawal(self.livestock_group)
		before = self.get_doc_before_save()
		if before and before.livestock_group != self.livestock_group:
			refresh_withdrawal(before.livestock_group)

	def on_trash(self):
		"""Takes the treatment's dates out of the group's withdrawal dates."""
		refresh_withdrawal(self.livestock_group, leaving=self.name)


def refresh_withdrawal(group, leaving=None):
	"""Sets a group's milk and meat withdrawal dates, and each treated animal's Withdrawal Until, from
	the group's treatments. An animal no treatment covers keeps the date people entered."""
	if not group or not frappe.db.exists("Livestock Group", group):
		return
	# Lock the group so two treatments saved together leave the later dates.
	# The farm lock first, as every season and group save takes it.
	hold_farm_lock()
	frappe.db.get_value("Livestock Group", group, "name", for_update=True)
	filters = {"livestock_group": group}
	if leaving:
		filters["name"] = ["!=", leaving]
	treatments = frappe.get_all(
		"Livestock Treatment", filters=filters, fields=["animal_tag", "milk_until", "meat_until"]
	)
	frappe.db.set_value(
		"Livestock Group",
		group,
		{
			"milk_hold_until": safety.latest(t.milk_until for t in treatments),
			"meat_hold_until": safety.latest(t.meat_until for t in treatments),
		},
		update_modified=False,
	)
	animals = frappe.get_all(
		"Livestock Animal",
		filters={"parenttype": "Livestock Group", "parent": group},
		fields=["name", "tag_id", "withdrawal_until"],
	)
	for animal in animals:
		covering = safety.treatments_for(animal.tag_id, treatments)
		if not covering:
			continue
		until = safety.withdrawal_until(covering)
		if until != animal.withdrawal_until:
			frappe.db.set_value(
				"Livestock Animal", animal.name, "withdrawal_until", until, update_modified=False
			)
