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

"""Read an uploaded document for an importer: sent as text, or a File the caller may read."""

import frappe
from frappe import _


def document_bytes(text: str | bytes | None, file_url: str | None, field: str) -> bytes:
	"""``text`` as bytes, else the content of the File at ``file_url``. ``field`` names the text
	parameter in the error a caller sees when neither is given."""
	if text:
		return text.encode("utf-8") if isinstance(text, str) else text
	if not file_url:
		frappe.throw(_("Send the document as {0} or name an attached File with file_url").format(field))
	name = frappe.db.get_value("File", {"file_url": file_url}, "name")
	if not name:
		frappe.throw(_("No File has the URL {0}").format(file_url), frappe.DoesNotExistError)
	doc = frappe.get_doc("File", name)
	if not doc.has_permission("read"):
		frappe.throw(_("You may not read the File {0}").format(file_url), frappe.PermissionError)
	content = doc.get_content()
	return content.encode("utf-8") if isinstance(content, str) else content
