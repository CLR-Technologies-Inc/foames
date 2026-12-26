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

import math
import random
import unittest

from foames_ai_tasks import metrics as M

from tests import helpers


class ClassificationMetrics(unittest.TestCase):
	def test_accuracy_and_macro_f1(self):
		self.assertEqual(M.accuracy(["a", "b", "a"], ["a", "b", "b"]), 2 / 3)
		# class a: tp1 fp1 fn0 -> f1 2/3; class b: tp1 fp0 fn1 -> f1 2/3
		self.assertAlmostEqual(M.macro_f1(["a", "b", "a"], ["a", "b", "b"]), 2 / 3)
		self.assertEqual(M.macro_f1(["a", "a"], ["a", "a"]), 1.0)
		# classes absent from both sides are left out; a predicted-only class scores 0
		self.assertEqual(M.macro_f1(["a"], ["a"], labels=["a", "b", "c"]), 1.0)
		self.assertEqual(M.macro_f1(["b"], ["a"], labels=["a", "b", "c"]), 0.0)

	def test_average_precision(self):
		self.assertAlmostEqual(M.average_precision([0.9, 0.8, 0.1], [1, 0, 1]), (1 + 2 / 3) / 2)
		self.assertEqual(M.average_precision([0.9, 0.1], [1, 0]), 1.0)

	def test_bio_spans(self):
		self.assertEqual(M.bio_spans(["B-PART", "I-PART", "O", "B-MACH"]), {("PART", 0, 2), ("MACH", 3, 4)})


class RankingMetrics(unittest.TestCase):
	def test_recall_ndcg_rr(self):
		self.assertEqual(M.recall_at_k(["a", "b", "c"], {"c", "z"}, k=2), 0.0)
		self.assertEqual(M.recall_at_k(["a", "b", "c"], {"c", "z"}, k=3), 0.5)
		self.assertEqual(M.ndcg_at_k(["a", "b"], {"a": 1}), 1.0)
		self.assertAlmostEqual(M.ndcg_at_k(["b", "a"], {"a": 1}), 1 / math.log2(3))
		self.assertEqual(M.reciprocal_rank(["x", "y", "a"], {"a"}), 1 / 3)
		self.assertEqual(M.reciprocal_rank(["x"], {"a"}), 0.0)


class TextMetrics(unittest.TestCase):
	def test_token_f1_and_exact(self):
		self.assertEqual(M.token_f1("the press 3", "Press 3"), 1.0)  # articles and case are normalised
		self.assertAlmostEqual(M.token_f1("press 4", "press 3"), 0.5)
		self.assertEqual(M.token_f1(None, "press"), 0.0)
		self.assertEqual(M.exact_match("Press 3.", "press 3"), 1.0)

	def test_error_rates(self):
		self.assertEqual(M.edit_distance("kitten", "sitting"), 3)
		self.assertAlmostEqual(M.error_rate([M.wer_tokens("a b d")], [M.wer_tokens("a b c")]), 1 / 3)
		self.assertEqual(M.error_rate([None], [M.wer_tokens("a b")]), 1.0)

	def test_anls(self):
		self.assertEqual(M.anls("4711", ["4711"]), 1.0)
		self.assertAlmostEqual(M.anls("4712", ["4711"]), 0.75)
		self.assertEqual(M.anls("zzzz", ["4711"]), 0.0)

	def test_chrf_identity(self):
		self.assertAlmostEqual(M.chrf(["torque wrench"], ["torque wrench"]), 100.0, places=6)
		self.assertLess(M.chrf(["wrench"], ["torque wrench"]), 100.0)


class NumericMetrics(unittest.TestCase):
	def test_errors(self):
		self.assertEqual(M.mae([1, 2], [2, 4]), 1.5)
		self.assertAlmostEqual(M.rmse([0, 0], [3, 4]), math.sqrt(12.5))
		# naive one-step forecast error on history [1, 2, 3] is 1; forecast error 2 -> MASE 2
		self.assertEqual(M.mase([5], [3], [1, 2, 3]), 2.0)
		self.assertAlmostEqual(M.abs_rel([2.0], [1.0]), 1.0)

	def test_correlations(self):
		self.assertAlmostEqual(M.pearson([1, 2, 3], [2, 4, 6]), 1.0)
		self.assertAlmostEqual(M.spearman([1, 2, 3], [1, 4, 9]), 1.0)
		self.assertAlmostEqual(M.spearman([1, 2, 3], [3, 2, 1]), -1.0)
		self.assertEqual(M.ranks([10, 20, 20]), [1.0, 2.5, 2.5])


class VisionMetrics(unittest.TestCase):
	def test_box_iou(self):
		self.assertEqual(M.box_iou([0, 0, 2, 2], [0, 0, 2, 2]), 1.0)
		self.assertAlmostEqual(M.box_iou([0, 0, 2, 2], [1, 0, 2, 2]), 2 / 6)
		self.assertEqual(M.box_iou([0, 0, 1, 1], [5, 5, 1, 1]), 0.0)

	def test_coco_map_perfect_and_empty(self):
		truths = [[{"label": "nut", "box": [0, 0, 10, 10]}]]
		self.assertAlmostEqual(
			M.coco_map([[{"label": "nut", "box": [0, 0, 10, 10], "score": 1.0}]], truths), 1.0
		)
		self.assertEqual(M.coco_map([[]], truths), 0.0)

	def test_coco_stats_match_direct_map(self):
		rng = random.Random(5)
		for _ in range(25):
			preds, truths = [], []
			for _img in range(4):
				t = [
					{
						"label": rng.choice("ab"),
						"box": [
							rng.uniform(0, 40),
							rng.uniform(0, 40),
							rng.uniform(4, 20),
							rng.uniform(4, 20),
						],
					}
					for _ in range(rng.randint(0, 3))
				]
				p = [
					{
						"label": rng.choice("ab"),
						"box": [
							b + rng.uniform(-3, 3)
							for b in (
								x["box"]
								if x and rng.random() < 0.7
								else [rng.uniform(0, 40), rng.uniform(0, 40), 10, 10]
							)
						],
						"score": rng.random(),
					}
					for x in (t + [None] * rng.randint(0, 2))
				]
				preds.append(p)
				truths.append(t)
			stats = [M.coco_image_stats(p, t) for p, t in zip(preds, truths, strict=False)]
			self.assertAlmostEqual(M.coco_map_from_stats(stats), M.coco_map(preds, truths), places=9)

	def test_mean_iou_and_pck(self):
		self.assertEqual(M.mean_iou([[0, 1, 1, 0]], [[0, 1, 1, 0]], [0, 1]), 1.0)
		self.assertAlmostEqual(M.mean_iou([[0, 0, 1, 0]], [[0, 1, 1, 0]], [0, 1]), (2 / 3 + 1 / 2) / 2)
		self.assertEqual(M.pck([[0, 0], [10, 10]], [[1, 0], [0, 0]], 2.0), 0.5)

	def test_ssim(self):
		img = [float((x * 37 + y * 11) % 200) for y in range(8) for x in range(8)]
		self.assertAlmostEqual(M.ssim(img, img, 8, 8), 1.0)
		self.assertLess(M.ssim(img, [255 - v for v in img], 8, 8), 0.0)

	def test_chamfer_and_nearest(self):
		a = [(0, 0, 0), (1, 0, 0)]
		b = [(0, 0, 0), (1, 1, 0)]
		self.assertEqual(M.nearest_distances(a, b), [0.0, 1.0])
		rng = random.Random(3)
		pa = [(rng.random(), rng.random(), rng.random()) for _ in range(60)]
		pb = [(rng.random(), rng.random(), rng.random()) for _ in range(50)]
		brute = [min(math.dist(p, q) for q in pb) for p in pa]
		for got, want in zip(M.nearest_distances(pa, pb), brute, strict=False):
			self.assertAlmostEqual(got, want)
		back = [min(math.dist(q, p) for p in pa) for q in pb]
		self.assertAlmostEqual(
			M.chamfer(pa, pb), sum(brute) / len(brute) + sum(back) / len(back)
		)  # sum of both directions

	def test_kid_separates_distributions(self):
		rng = random.Random(1)
		x = [[rng.gauss(0, 1) for _ in range(4)] for _ in range(60)]
		x2 = [[rng.gauss(0, 1) for _ in range(4)] for _ in range(60)]
		y = [[rng.gauss(3, 1) for _ in range(4)] for _ in range(60)]
		same, far = M.kid(x, x2), M.kid(x, y)
		self.assertLess(abs(same), 0.5)  # unbiased estimate: near zero, either sign
		self.assertGreater(far, 20 * abs(same))


class AudioAndAgreement(unittest.TestCase):
	def test_si_sdr(self):
		ref = [math.sin(i / 3) for i in range(400)]
		self.assertEqual(M.si_sdr([2 * v for v in ref], ref), 100.0)  # scale invariant; capped at 100 dB
		noisy = [v + (0.1 if i % 2 else -0.1) for i, v in enumerate(ref)]
		self.assertAlmostEqual(
			M.si_sdr(noisy, ref), 10 * math.log10(sum(v * v for v in ref) / (0.01 * 400)), delta=0.5
		)

	def test_krippendorff_alpha(self):
		# ratings[unit][rater]
		same = {"a": {"r1": 1, "r2": 1}, "b": {"r1": 3, "r2": 3}, "c": {"r1": 5, "r2": 5}}
		self.assertAlmostEqual(M.krippendorff_alpha_interval(same), 1.0)
		opposed = {"a": {"r1": 1, "r2": 5}, "b": {"r1": 5, "r2": 1}}
		self.assertLess(M.krippendorff_alpha_interval(opposed), 0.0)
		self.assertIsNone(M.krippendorff_alpha_interval({"a": {"r1": 3}}))

	def test_percentile(self):
		self.assertEqual(M.percentile([1, 2, 3, 4], 0.5), 2.5)
		self.assertEqual(M.percentile([7], 0.95), 7)


if __name__ == "__main__":
	unittest.main()
