"""Dev most common text: every label is read as the dev label text closest to all others
(the dev text with the lowest total character edit distance to the rest)."""

from foames_ai_tasks import metrics as M

NAME = "dev-most-common-text"


def make(dev_items, ctx):
    texts = sorted({i.reference for i in dev_items})
    chars = {t: M.cer_chars(t) for t in texts}
    best = min(texts, key=lambda t: (sum(M.edit_distance(chars[t], chars[u]) for u in texts), t))
    return lambda item, out_dir: {"text": best}
