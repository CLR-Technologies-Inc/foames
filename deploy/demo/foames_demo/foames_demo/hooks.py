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

app_name = "foames_demo"
app_title = "FoaMES Demo"
app_publisher = "CLR Technologies Inc."
app_description = (
	"Public demo settings for FoaMES: coffee sample records, a shared demo login and its guard rails"
)
app_email = "dev@clrtechnologies.co"
app_license = "apache-2.0"

# FoaMES must be installed first: the sample records use its DocTypes and roles.
required_apps = ["foames"]

after_install = "foames_demo.lockdown.apply"

# The notice every visitor sees, on the login page and in the desk.
app_include_js = ["/assets/foames_demo/js/foames_demo.js"]
app_include_css = ["/assets/foames_demo/css/foames_demo.css"]
web_include_js = ["/assets/foames_demo/js/foames_demo.js"]
web_include_css = ["/assets/foames_demo/css/foames_demo.css"]

# The shared account's password is published, so nobody may change it or reset any password here.
override_whitelisted_methods = {
	"frappe.core.doctype.user.user.update_password": "foames_demo.lockdown.refuse_password_change",
	"frappe.core.doctype.user.user.reset_password": "foames_demo.lockdown.refuse_password_change",
	"frappe.core.doctype.user.user.sign_up": "foames_demo.lockdown.refuse_sign_up",
}

doc_events = {
	"User": {
		"validate": "foames_demo.lockdown.protect_demo_user",
		"before_rename": "foames_demo.lockdown.refuse_user_rename",
	},
	"File": {"validate": "foames_demo.lockdown.check_upload"},
}
