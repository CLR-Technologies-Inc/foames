"""The metrics the task scorers use, written out in full with the standard library.

Each function documents its exact definition, so a published score can be recomputed by hand
or with another implementation. Where a metric has well-known variants, the docstring names the
one used here and the task README repeats it.
"""

from __future__ import annotations

import math
import re
import string
import unicodedata
from collections import Counter
from collections.abc import Sequence

# ---------------------------------------------------------------- classification


def accuracy(preds: Sequence, refs: Sequence) -> float:
    """Share of items whose prediction equals the reference. A failed item (None) is wrong."""
    if not refs:
        return 0.0
    return sum(1 for p, r in zip(preds, refs) if p is not None and p == r) / len(refs)


def macro_f1(preds: Sequence, refs: Sequence, labels: Sequence | None = None) -> float:
    """Unweighted mean of per-class F1 over ``labels`` (default: the classes in ``refs``).

    A failed item (None) counts as a false negative for its true class. A class with no
    reference and no prediction is left out when ``labels`` is not given.
    """
    classes = list(labels) if labels is not None else sorted(set(refs), key=str)
    if not classes:
        return 0.0
    f1s = []
    for c in classes:
        tp = sum(1 for p, r in zip(preds, refs) if p == c and r == c)
        fp = sum(1 for p, r in zip(preds, refs) if p == c and r != c)
        fn = sum(1 for p, r in zip(preds, refs) if p != c and r == c)
        f1s.append(0.0 if tp == 0 else 2 * tp / (2 * tp + fp + fn))
    return sum(f1s) / len(f1s)


def average_precision(scores: Sequence[float | None], labels: Sequence[int]) -> float:
    """PR-AUC as average precision: the mean of precision at each positive, ranked by score.

    Ties are broken by item order, which the scorer fixes. A failed item (None score) is ranked
    last. Equals scikit-learn's ``average_precision_score`` when there are no ties.
    """
    positives = sum(1 for y in labels if y)
    if positives == 0:
        return 0.0
    order = sorted(
        range(len(labels)),
        key=lambda i: (scores[i] is None, -(scores[i] if scores[i] is not None else 0.0), i),
    )
    hits = 0
    total = 0.0
    for rank, i in enumerate(order, start=1):
        if labels[i]:
            hits += 1
            total += hits / rank
    return total / positives


def set_f1(pred_sets: Sequence[set], ref_sets: Sequence[set]) -> tuple[float, float, float]:
    """Micro precision, recall and F1 over sets (entity spans, tagged frames). None = empty."""
    tp = fp = fn = 0
    for p, r in zip(pred_sets, ref_sets):
        p = p or set()
        tp += len(p & r)
        fp += len(p - r)
        fn += len(r - p)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    if tp + fp + fn == 0:
        return 1.0, 1.0, 1.0
    return precision, recall, f1


def bio_spans(tags: Sequence[str]) -> set[tuple[str, int, int]]:
    """Entity spans (type, start, end exclusive) from BIO tags. An I- without a B- starts a span."""
    spans = set()
    kind = None
    start = 0
    for i, tag in enumerate(list(tags) + ["O"]):
        if tag.startswith("B-") or tag == "O" or (tag.startswith("I-") and tag[2:] != kind):
            if kind is not None:
                spans.add((kind, start, i))
                kind = None
            if tag.startswith(("B-", "I-")):
                kind, start = tag[2:], i
    return spans


# ---------------------------------------------------------------- ranking and retrieval


def recall_at_k(ranked: Sequence, relevant: set, k: int = 10) -> float:
    """Share of the relevant items that appear in the first ``k`` of ``ranked``."""
    if not relevant:
        return 0.0
    return len(set(list(ranked)[:k]) & set(relevant)) / len(relevant)


def ndcg_at_k(ranked: Sequence, gains: dict, k: int = 10) -> float:
    """nDCG@k with gain ``gains[id]`` (0 when absent) and discount 1/log2(rank + 1)."""
    dcg = sum(gains.get(doc, 0.0) / math.log2(i + 2) for i, doc in enumerate(list(ranked)[:k]))
    ideal = sorted(gains.values(), reverse=True)[:k]
    idcg = sum(g / math.log2(i + 2) for i, g in enumerate(ideal))
    return dcg / idcg if idcg > 0 else 0.0


def reciprocal_rank(ranked: Sequence, relevant: set) -> float:
    """1 / rank of the first relevant item, 0 when none is ranked."""
    for i, doc in enumerate(ranked, start=1):
        if doc in relevant:
            return 1.0 / i
    return 0.0


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return 0.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


def rank_by_cosine(query: Sequence[float], docs: dict[str, Sequence[float]]) -> list[str]:
    """Document ids by descending cosine similarity, ties broken by id."""
    return sorted(docs, key=lambda d: (-cosine(query, docs[d]), d))


# ---------------------------------------------------------------- text

_ARTICLES = re.compile(r"\b(a|an|the)\b")
_PUNCT = set(string.punctuation)


def normalize_answer(text: str) -> str:
    """SQuAD normalisation: lower case, no punctuation, no articles, single spaces."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = "".join(ch for ch in text if ch not in _PUNCT)
    text = _ARTICLES.sub(" ", text)
    return " ".join(text.split())


def token_f1(pred: str | None, ref: str) -> float:
    """SQuAD token F1 between the normalised prediction and reference."""
    if pred is None:
        return 0.0
    p = normalize_answer(pred).split()
    r = normalize_answer(ref).split()
    if not p or not r:
        return float(p == r)
    common = Counter(p) & Counter(r)
    same = sum(common.values())
    if same == 0:
        return 0.0
    precision = same / len(p)
    recall = same / len(r)
    return 2 * precision * recall / (precision + recall)


def exact_match(pred: str | None, ref: str) -> float:
    return float(pred is not None and normalize_answer(pred) == normalize_answer(ref))


def edit_distance(a: Sequence, b: Sequence) -> int:
    """Levenshtein distance (insert, delete, substitute all cost 1)."""
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, start=1):
        cur = [i]
        for j, y in enumerate(b, start=1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def error_rate(preds: Sequence[Sequence | None], refs: Sequence[Sequence]) -> float:
    """Corpus error rate: total edit distance / total reference length. None = empty output."""
    errors = sum(edit_distance(p or [], r) for p, r in zip(preds, refs))
    length = sum(len(r) for r in refs)
    return errors / length if length else 0.0


def wer_tokens(text: str | None) -> list[str]:
    """Words for WER: lower case, punctuation removed except inside numbers, split on spaces."""
    if text is None:
        return []
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"(?<!\d)[.,](?!\d)", " ", text)
    text = "".join(ch if ch not in _PUNCT or ch in ".-" else " " for ch in text)
    return text.split()


def cer_chars(text: str | None) -> list[str]:
    """Characters for CER: upper case (labels are upper case), spaces collapsed."""
    if text is None:
        return []
    return list(" ".join(unicodedata.normalize("NFKC", text).upper().split()))


def anls(pred: str | None, answers: Sequence[str], threshold: float = 0.5) -> float:
    """ANLS for one question: max over answers of 1 - NL when NL < threshold, else 0.

    NL is the normalised Levenshtein distance on lower-cased, whitespace-trimmed strings.
    """
    if pred is None:
        return 0.0
    p = " ".join(pred.lower().split())
    best = 0.0
    for ans in answers:
        a = " ".join(ans.lower().split())
        longest = max(len(p), len(a))
        nl = edit_distance(p, a) / longest if longest else 0.0
        best = max(best, 1 - nl if nl < threshold else 0.0)
    return best


def _char_ngrams(text: str, n: int) -> Counter:
    text = text.replace(" ", "")
    return Counter(text[i : i + n] for i in range(len(text) - n + 1))


def _word_ngrams(text: str, n: int) -> Counter:
    words = text.split()
    return Counter(tuple(words[i : i + n]) for i in range(len(words) - n + 1))


def chrf_stats(hyp: str | None, ref: str, char_order: int = 6) -> list[list[int]]:
    """Per-sentence chrF statistics: [matches, hypothesis n-grams, reference n-grams] per n."""
    hyp = hyp or ""
    out = []
    for n in range(1, char_order + 1):
        h = _char_ngrams(hyp, n)
        r = _char_ngrams(ref, n)
        out.append([sum((h & r).values()), sum(h.values()), sum(r.values())])
    return out


def chrf_from_stats(per_sentence: Sequence[list[list[int]]], beta: float = 2.0) -> float:
    """Corpus chrF from summed ``chrf_stats``; identical to ``chrf`` on the same sentences."""
    if not per_sentence:
        return 0.0
    order = len(per_sentence[0])
    stats = [[sum(s[n][k] for s in per_sentence) for k in range(3)] for n in range(order)]
    precs, recs = [], []
    for match, hyp_total, ref_total in stats:
        if ref_total == 0:
            continue
        precs.append(match / hyp_total if hyp_total else 0.0)
        recs.append(match / ref_total)
    if not recs:
        return 0.0
    p = sum(precs) / len(precs)
    r = sum(recs) / len(recs)
    if p + r == 0:
        return 0.0
    b2 = beta * beta
    return 100 * (1 + b2) * p * r / (b2 * p + r)


def chrf(hyps: Sequence[str | None], refs: Sequence[str], char_order: int = 6, beta: float = 2.0) -> float:
    """Corpus chrF (Popovic 2015) on a 0-100 scale, as sacreBLEU computes it.

    Character n-gram statistics (n = 1..6, spaces removed) are summed over the corpus, then
    precision and recall are averaged over n, and combined as F-beta with beta = 2. A failed
    item (None) is an empty hypothesis.
    """
    stats = [[0, 0, 0] for _ in range(char_order)]  # matches, hyp total, ref total
    for hyp, ref in zip(hyps, refs):
        hyp = hyp or ""
        for n in range(1, char_order + 1):
            h = _char_ngrams(hyp, n)
            r = _char_ngrams(ref, n)
            stats[n - 1][0] += sum((h & r).values())
            stats[n - 1][1] += sum(h.values())
            stats[n - 1][2] += sum(r.values())
    precs, recs = [], []
    for match, hyp_total, ref_total in stats:
        if ref_total == 0:
            continue
        precs.append(match / hyp_total if hyp_total else 0.0)
        recs.append(match / ref_total)
    if not recs:
        return 0.0
    p = sum(precs) / len(precs)
    r = sum(recs) / len(recs)
    if p + r == 0:
        return 0.0
    b2 = beta * beta
    return 100 * (1 + b2) * p * r / (b2 * p + r)


# ---------------------------------------------------------------- regression and forecasting


def mae(preds: Sequence[float], refs: Sequence[float]) -> float:
    return sum(abs(p - r) for p, r in zip(preds, refs)) / len(refs) if refs else 0.0


def rmse(preds: Sequence[float], refs: Sequence[float]) -> float:
    return math.sqrt(sum((p - r) ** 2 for p, r in zip(preds, refs)) / len(refs)) if refs else 0.0


def mase(forecast: Sequence[float], actual: Sequence[float], history: Sequence[float], season: int = 1) -> float:
    """MASE (Hyndman and Koehler 2006): forecast MAE over the in-sample MAE of the seasonal
    naive forecast with period ``season`` on ``history``."""
    diffs = [abs(history[i] - history[i - season]) for i in range(season, len(history))]
    scale = sum(diffs) / len(diffs) if diffs else 0.0
    if scale == 0:
        scale = 1e-9
    return mae(forecast, actual) / scale


def abs_rel(pred: Sequence[float], ref: Sequence[float]) -> float:
    """Mean of |pred - ref| / ref over pixels with ref > 0."""
    pairs = [(p, r) for p, r in zip(pred, ref) if r > 0]
    return sum(abs(p - r) / r for p, r in pairs) / len(pairs) if pairs else 0.0


# ---------------------------------------------------------------- correlation


def ranks(values: Sequence[float]) -> list[float]:
    """1-based ranks with ties given their average rank."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            out[order[k]] = avg
        i = j + 1
    return out


def pearson(x: Sequence[float], y: Sequence[float]) -> float:
    n = len(x)
    if n < 2:
        return 0.0
    mx, my = sum(x) / n, sum(y) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx == 0 or syy == 0:
        return 0.0
    return sxy / math.sqrt(sxx * syy)


def spearman(x: Sequence[float], y: Sequence[float]) -> float:
    """Spearman's rho: Pearson correlation of the average ranks. 0 when either side is constant."""
    return pearson(ranks(x), ranks(y))


# ---------------------------------------------------------------- detection and segmentation


def box_iou(a: Sequence[float], b: Sequence[float]) -> float:
    """IoU of two boxes [x, y, width, height]."""
    ax2, ay2 = a[0] + a[2], a[1] + a[3]
    bx2, by2 = b[0] + b[2], b[1] + b[3]
    iw = max(0.0, min(ax2, bx2) - max(a[0], b[0]))
    ih = max(0.0, min(ay2, by2) - max(a[1], b[1]))
    inter = iw * ih
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


def coco_map(
    detections: Sequence[Sequence[dict]],
    truths: Sequence[Sequence[dict]],
    thresholds: Sequence[float] | None = None,
) -> float:
    """COCO mAP@[.50:.95]: mean over IoU thresholds 0.50, 0.55, ..., 0.95 and over classes of
    the 101-point interpolated average precision.

    ``detections[i]`` and ``truths[i]`` are lists of ``{"label", "box", "score"}`` for image i
    (``score`` only on detections). Detections are matched greedily by descending score to the
    unmatched truth of the same label with the highest IoU at or above the threshold. Classes
    with no truth are left out. A failed image has no detections.
    """
    if thresholds is None:
        thresholds = [0.5 + 0.05 * i for i in range(10)]
    classes = sorted({t["label"] for ts in truths for t in ts})
    if not classes:
        return 0.0
    per_threshold = []
    for thr in thresholds:
        aps = []
        for cls in classes:
            dets = []
            n_truth = 0
            for img, (ds, ts) in enumerate(zip(detections, truths)):
                n_truth += sum(1 for t in ts if t["label"] == cls)
                for k, d in enumerate(ds or []):
                    if d["label"] == cls:
                        dets.append((-float(d.get("score", 0.0)), img, k, d))
            dets.sort(key=lambda x: (x[0], x[1], x[2]))
            used: set[tuple[int, int]] = set()
            tps = []
            for _, img, _, d in dets:
                best, best_j = thr, None
                for j, t in enumerate(truths[img]):
                    if t["label"] != cls or (img, j) in used:
                        continue
                    iou = box_iou(d["box"], t["box"])
                    if iou >= best:
                        best, best_j = iou, j
                if best_j is None:
                    tps.append(0)
                else:
                    used.add((img, best_j))
                    tps.append(1)
            aps.append(_ap101(tps, n_truth))
        per_threshold.append(sum(aps) / len(aps))
    return sum(per_threshold) / len(per_threshold)


def coco_image_stats(detections: Sequence[dict] | None, truths: Sequence[dict], thresholds: Sequence[float] | None = None) -> dict:
    """Per-image matching for :func:`coco_map_from_stats`, so a bootstrap does not redo it.

    Matching in COCO happens inside one image, so each detection's hit or miss depends only on
    that image. Returns the truth count per class and, per IoU threshold, one
    ``(label, score, k, hit)`` row per detection.
    """
    if thresholds is None:
        thresholds = [0.5 + 0.05 * i for i in range(10)]
    dets = sorted(enumerate(detections or []), key=lambda kd: (-float(kd[1].get("score", 0.0)), kd[0]))
    n_truth = Counter(t["label"] for t in truths)
    per_thr = []
    for thr in thresholds:
        used: set[int] = set()
        rows = []
        for k, d in dets:
            best, best_j = thr, None
            for j, t in enumerate(truths):
                if t["label"] != d["label"] or j in used:
                    continue
                iou = box_iou(d["box"], t["box"])
                if iou >= best:
                    best, best_j = iou, j
            if best_j is not None:
                used.add(best_j)
            rows.append((d["label"], float(d.get("score", 0.0)), k, 0 if best_j is None else 1))
        per_thr.append(rows)
    return {"n_truth": dict(n_truth), "rows": per_thr}


def coco_map_from_stats(stats: Sequence[dict]) -> float:
    """COCO mAP@[.50:.95] from :func:`coco_image_stats` results; equals :func:`coco_map`."""
    n_truth = Counter()
    for s in stats:
        n_truth.update(s["n_truth"])
    classes = sorted(c for c, n in n_truth.items() if n > 0)
    if not classes or not stats:
        return 0.0
    n_thr = len(stats[0]["rows"])
    per_threshold = []
    for t in range(n_thr):
        buckets: dict = {cls: [] for cls in classes}
        for s in stats:  # rows inside an image are already in (-score, k) order
            for label, score, _k, hit in s["rows"][t]:
                b = buckets.get(label)
                if b is not None:
                    b.append((score, hit))
        aps = []
        for cls in classes:
            dets = buckets[cls]
            dets.sort(key=lambda d: -d[0])  # stable: ties keep image order, as in coco_map
            aps.append(_ap101([d[1] for d in dets], n_truth[cls]))
        per_threshold.append(sum(aps) / len(aps))
    return sum(per_threshold) / len(per_threshold)


def _ap101(tps: list[int], n_truth: int) -> float:
    if n_truth == 0:
        return 0.0
    precisions, recalls = [], []
    tp = 0
    for i, hit in enumerate(tps, start=1):
        tp += hit
        precisions.append(tp / i)
        recalls.append(tp / n_truth)
    for i in range(len(precisions) - 2, -1, -1):
        precisions[i] = max(precisions[i], precisions[i + 1])
    # Recalls never decrease, so one forward pointer finds the first rank reaching each level.
    total = 0.0
    j, n = 0, len(recalls)
    for k in range(101):
        r = k / 100 - 1e-12
        while j < n and recalls[j] < r:
            j += 1
        if j == n:
            break
        total += precisions[j]
    return total / 101


def mean_iou(pred_masks: Sequence[Sequence[int] | None], ref_masks: Sequence[Sequence[int]], classes: Sequence[int]) -> float:
    """Mean over ``classes`` of IoU accumulated over the whole split (intersection and union
    summed over items, then divided). A failed item predicts class 0 everywhere."""
    inter = Counter()
    union = Counter()
    for p, r in zip(pred_masks, ref_masks):
        if p is None:
            p = [0] * len(r)
        for a, b in zip(p, r):
            for c in classes:
                pa, rb = a == c, b == c
                if pa and rb:
                    inter[c] += 1
                if pa or rb:
                    union[c] += 1
    vals = [inter[c] / union[c] for c in classes if union[c] > 0]
    return sum(vals) / len(vals) if vals else 0.0


def pck(pred: Sequence[Sequence[float]], ref: Sequence[Sequence[float]], threshold: float) -> float:
    """Share of keypoints within ``threshold`` pixels of the reference. Missing points miss."""
    if not ref:
        return 0.0
    hits = 0
    for i, r in enumerate(ref):
        if i < len(pred) and pred[i] is not None:
            p = pred[i]
            if math.hypot(p[0] - r[0], p[1] - r[1]) <= threshold:
                hits += 1
    return hits / len(ref)


# ---------------------------------------------------------------- images, distributions, 3D


def ssim(a: Sequence[float], b: Sequence[float], width: int, height: int, win: int = 7) -> float:
    """Mean SSIM (Wang et al. 2004) on greyscale 0-255 samples with a ``win`` x ``win`` uniform
    window, K1 = 0.01, K2 = 0.03, sample covariances, averaged over every full window. This is
    scikit-image's ``structural_similarity`` with its defaults for 2-D greyscale data."""
    c1 = (0.01 * 255) ** 2
    c2 = (0.03 * 255) ** 2
    if width < win or height < win:
        raise ValueError("image smaller than the SSIM window")
    n = win * win
    cov_norm = n / (n - 1)

    def integral(values):
        table = [[0.0] * (width + 1) for _ in range(height + 1)]
        for y in range(height):
            row = 0.0
            base = y * width
            for x in range(width):
                row += values[base + x]
                table[y + 1][x + 1] = table[y][x + 1] + row
        return table

    def box(table, x, y):
        return table[y + win][x + win] - table[y][x + win] - table[y + win][x] + table[y][x]

    ia, ib = integral(a), integral(b)
    iaa = integral([v * v for v in a])
    ibb = integral([v * v for v in b])
    iab = integral([u * v for u, v in zip(a, b)])
    total = 0.0
    count = 0
    for oy in range(height - win + 1):
        for ox in range(width - win + 1):
            mu_a = box(ia, ox, oy) / n
            mu_b = box(ib, ox, oy) / n
            va = cov_norm * (box(iaa, ox, oy) / n - mu_a * mu_a)
            vb = cov_norm * (box(ibb, ox, oy) / n - mu_b * mu_b)
            vab = cov_norm * (box(iab, ox, oy) / n - mu_a * mu_b)
            num = (2 * mu_a * mu_b + c1) * (2 * vab + c2)
            den = (mu_a * mu_a + mu_b * mu_b + c1) * (va + vb + c2)
            total += num / den
            count += 1
    return total / count


def kid(x: Sequence[Sequence[float]], y: Sequence[Sequence[float]]) -> float:
    """Kernel Inception Distance form (Binkowski et al. 2018): the unbiased MMD^2 between two
    feature sets with the polynomial kernel k(a, b) = (a.b / d + 1)^3."""
    m, n = len(x), len(y)
    if m < 2 or n < 2:
        raise ValueError("KID needs at least two samples on each side")
    d = len(x[0])

    def k(a, b):
        return (sum(p * q for p, q in zip(a, b)) / d + 1) ** 3

    kxx = sum(k(x[i], x[j]) for i in range(m) for j in range(m) if i != j) / (m * (m - 1))
    kyy = sum(k(y[i], y[j]) for i in range(n) for j in range(n) if i != j) / (n * (n - 1))
    kxy = sum(k(a, b) for a in x for b in y) / (m * n)
    return kxx + kyy - 2 * kxy


def chamfer(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]]) -> float:
    """Symmetric Chamfer distance: mean nearest-neighbour Euclidean distance from a to b plus
    the same from b to a (distances, not squared distances)."""

    def one_way(p, q):
        total = 0.0
        for u in p:
            best = min((u[0] - v[0]) ** 2 + (u[1] - v[1]) ** 2 + (u[2] - v[2]) ** 2 for v in q)
            total += math.sqrt(best)
        return total / len(p)

    return one_way(a, b) + one_way(b, a)


def nearest_distances(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]]) -> list[float]:
    """For each point of ``a``, the Euclidean distance to its nearest point of ``b``. Uses a
    sweep over ``b`` sorted by x, so it stays fast for a few thousand points."""
    import bisect

    pts = sorted(b)
    xs = [q[0] for q in pts]
    out = []
    for u in a:
        best = float("inf")
        i = bisect.bisect_left(xs, u[0])
        lo, hi = i - 1, i
        while lo >= 0 or hi < len(pts):
            if hi < len(pts):
                dx = pts[hi][0] - u[0]
                if dx * dx >= best:
                    hi = len(pts)
                else:
                    q = pts[hi]
                    best = min(best, dx * dx + (q[1] - u[1]) ** 2 + (q[2] - u[2]) ** 2)
                    hi += 1
            if lo >= 0:
                dx = u[0] - pts[lo][0]
                if dx * dx >= best:
                    lo = -1
                else:
                    q = pts[lo]
                    best = min(best, dx * dx + (q[1] - u[1]) ** 2 + (q[2] - u[2]) ** 2)
                    lo -= 1
        out.append(math.sqrt(best))
    return out


# ---------------------------------------------------------------- audio


def si_sdr(estimate: Sequence[float], reference: Sequence[float]) -> float:
    """Scale-invariant SDR in dB (Le Roux et al. 2019), both signals mean-removed."""
    n = min(len(estimate), len(reference))
    est = list(estimate[:n])
    ref = list(reference[:n])
    me = sum(est) / n
    mr = sum(ref) / n
    est = [v - me for v in est]
    ref = [v - mr for v in ref]
    rr = sum(v * v for v in ref)
    if rr == 0:
        return 0.0
    alpha = sum(e * r for e, r in zip(est, ref)) / rr
    target = [alpha * r for r in ref]
    noise = [e - t for e, t in zip(est, target)]
    tt = sum(v * v for v in target)
    nn = sum(v * v for v in noise)
    if nn == 0:
        return 100.0
    if tt == 0:
        return -100.0
    return max(-100.0, min(100.0, 10 * math.log10(tt / nn)))


# ---------------------------------------------------------------- agreement and intervals


def krippendorff_alpha_interval(ratings: dict[str, dict[str, float]]) -> float | None:
    """Krippendorff's alpha with the interval metric. ``ratings[unit][rater] = value``.

    Units with fewer than two ratings are left out. Returns None when there is nothing to
    compare, and 1.0 when every value is identical.
    """
    units = [list(v.values()) for v in ratings.values() if len(v) >= 2]
    values = [x for u in units for x in u]
    n = len(values)
    if n < 2 or not units:
        return None
    do = 0.0
    for u in units:
        m = len(u)
        do += sum((a - b) ** 2 for i, a in enumerate(u) for j, b in enumerate(u) if i != j) / (m - 1)
    do /= n
    de = sum((a - b) ** 2 for i, a in enumerate(values) for j, b in enumerate(values) if i != j) / (n * (n - 1))
    if de == 0:
        return 1.0
    return 1 - do / de


def percentile(sorted_values: Sequence[float], q: float) -> float:
    """Linear-interpolation percentile (numpy's default) of already sorted values, q in [0, 1]."""
    if not sorted_values:
        return float("nan")
    pos = (len(sorted_values) - 1) * q
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)
