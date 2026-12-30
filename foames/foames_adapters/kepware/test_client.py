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

import base64
import unittest

from foames.foames_adapters.kepware.client import (
	AUTH_BEARER,
	ConfigClient,
	KepwareError,
	_rows,
	name_of,
)
from foames.foames_adapters.kepware.fake import FakeKepware
from foames.foames_adapters.rest_transport import HttpResponse


def tree():
	return {
		"channels": {
			"Channel 1": {
				"devices": {
					"Press A": {
						"tags": {
							"State": {"servermain.TAG_ADDRESS": "R0001", "servermain.TAG_DATA_TYPE": 5},
							"Count": {"servermain.TAG_ADDRESS": "R0002"},
						},
						"tag_groups": {"Motors": {"tags": {"Speed": {"servermain.TAG_ADDRESS": "R0010"}}}},
					}
				}
			}
		}
	}


def client(fake=None, **kwargs):
	defaults = {
		"base_url": "https://kep.example.com:57512",
		"auth_method": "basic",
		"username": "foames",
		"password": "shh",
	}
	defaults.update(kwargs)
	return ConfigClient(**defaults, transport=fake or FakeKepware(tree()))


class TestRequests(unittest.TestCase):
	def test_project_url_and_basic_auth(self):
		fake = FakeKepware(tree())
		project = client(fake).project()
		self.assertEqual(project["common.ALLTYPES_NAME"], "Project")
		_method, url, headers, _body = fake.requests[-1]
		self.assertEqual(url, "https://kep.example.com:57512/config/v1/project")
		expected = "Basic " + base64.b64encode(b"foames:shh").decode()
		self.assertEqual(headers["Authorization"], expected)

	def test_bearer_auth(self):
		fake = FakeKepware(tree())
		client(fake, auth_method=AUTH_BEARER, token="tok").channels()
		self.assertEqual(fake.requests[-1][2]["Authorization"], "Bearer tok")

	def test_names_are_quoted_in_the_path(self):
		fake = FakeKepware(tree())
		client(fake).tags("Channel 1", "Press A")
		url = fake.requests[-1][1]
		self.assertIn("/channels/Channel%201/devices/Press%20A/tags", url)


class TestCollections(unittest.TestCase):
	def test_channels_devices_tags(self):
		c = client()
		channels = c.channels()
		self.assertEqual([name_of(row) for row in channels], ["Channel 1"])
		devices = c.devices("Channel 1")
		self.assertEqual([name_of(row) for row in devices], ["Press A"])
		tags = c.tags("Channel 1", "Press A")
		self.assertEqual([name_of(row) for row in tags], ["State", "Count"])
		self.assertEqual(tags[0]["servermain.TAG_ADDRESS"], "R0001")

	def test_single_tag(self):
		tag = client().tag("Channel 1", "Press A", "State")
		self.assertEqual(tag["servermain.TAG_ADDRESS"], "R0001")

	def test_tag_groups_and_group_tags(self):
		c = client()
		self.assertEqual([name_of(row) for row in c.tag_groups("Channel 1", "Press A")], ["Motors"])
		self.assertEqual(name_of(c.group_tags("Channel 1", "Press A", "Motors")[0]), "Speed")

	def test_missing_object_is_an_error(self):
		with self.assertRaises(KepwareError) as ctx:
			client().channel("Nope")
		self.assertIn("HTTP 404", str(ctx.exception))
		self.assertFalse(ctx.exception.transient)

	def test_server_error_is_transient(self):
		with self.assertRaises(KepwareError) as ctx:
			client(FakeKepware(tree(), status=503)).channels()
		self.assertTrue(ctx.exception.transient)

	def test_write_verbs_refused(self):
		fake = FakeKepware(tree())
		response = fake("POST", "https://kep.example.com:57512/config/v1/project/channels", {}, b"{}", 30)
		self.assertEqual(response.status, 405)


class TestRows(unittest.TestCase):
	def test_list_envelope_dict_and_bare(self):
		self.assertEqual(_rows([{"a": 1}]), [{"a": 1}])
		self.assertEqual(_rows({"items": [{"a": 1}]}), [{"a": 1}])
		self.assertEqual(
			_rows({"X": {"a": 1}, "Y": {"b": 2}}), [{"a": 1, "_name": "X"}, {"b": 2, "_name": "Y"}]
		)
		self.assertEqual(_rows(None), [])

	def test_name_of(self):
		self.assertEqual(name_of({"common.ALLTYPES_NAME": "A"}), "A")
		self.assertEqual(name_of({"_name": "B"}), "B")
		self.assertEqual(name_of({}), "")


class TestRedirects(unittest.TestCase):
	def test_a_redirect_is_an_error_and_not_an_empty_read(self):
		def transport(method, url, headers, body, timeout):
			return HttpResponse(302, {"Location": "https://elsewhere.example.net/"}, b"")

		with self.assertRaises(KepwareError):
			client(transport).project()


if __name__ == "__main__":
	unittest.main()
