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

"""Dev mean image: every sample is the pixel-wise mean of the dev reference patches."""

from foames_ai_tasks import media

NAME = "dev-mean-image"


def make(dev_items, ctx):
	imgs = [media.read_png(ctx.media(i.reference["image"])).gray() for i in dev_items]
	avg = bytearray(round(sum(c) / len(c)) for c in zip(*imgs, strict=False))
	img = media.Image(32, 32, 1, avg)

	def predict(item, out_dir):
		media.write_png(out_dir / "sample.png", img)
		return {"image": str(out_dir / "sample.png")}

	return predict
