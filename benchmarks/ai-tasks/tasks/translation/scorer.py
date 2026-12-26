"""Corpus chrF (sacreBLEU definition, 0-100) and glossary-term accuracy."""

import unicodedata

from foames_ai_tasks import metrics as M
from foames_ai_tasks.taskkit import example, item

METRICS = {
    "chrf": {"higher_is_better": True, "description": "Corpus chrF (character 6-grams, beta 2), 0-100."},
    "terminology_accuracy": {"higher_is_better": True, "description": "Share of required glossary terms that appear in the translation (case-insensitive)."},
}


def _norm(text):
    return unicodedata.normalize("NFC", text).casefold()


def item_stats(pred, item, ctx):
    hyp = None if pred is None else unicodedata.normalize("NFC", pred["translation"])
    terms = item.reference["terms"]
    found = 0 if hyp is None else sum(1 for t in terms if _norm(t) in _norm(hyp))
    return {"chrf": M.chrf_stats(hyp, item.reference["translation"]), "found": found, "terms": len(terms)}


def aggregate(stats, items, ctx):
    terms = sum(s["terms"] for s in stats)
    return {
        "chrf": M.chrf_from_stats([s["chrf"] for s in stats]),
        "terminology_accuracy": sum(s["found"] for s in stats) / terms if terms else 0.0,
    }


def oracle(item, out_dir, ctx):
    return {"translation": item.reference["translation"]}


def examples(ctx):
    inp = {"text": "Clean the spindle.", "source_language": "en", "target_language": "de", "glossary": {"spindle": "Spindel"}}
    it = item("x1", inp, {"translation": "Reinigen Sie die Spindel.", "terms": ["Spindel"]})
    return [
        example("reference", "correct", [it], [{"translation": "Reinigen Sie die Spindel."}], {"chrf": 100.0, "terminology_accuracy": 1.0}),
        example("other term", "incorrect", [it], [{"translation": "Reinigen Sie die Welle."}], {"terminology_accuracy": 0.0}),
        example("empty object", "malformed", [it], [{}], {"chrf": 0.0, "terminology_accuracy": 0.0}),
    ]
