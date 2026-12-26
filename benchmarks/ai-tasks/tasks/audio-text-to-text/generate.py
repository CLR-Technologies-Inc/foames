"""Spoken operator notes with a question about one fact in the note. Split by machine type."""

from foames_ai_tasks import audio as A
from foames_ai_tasks.synth import Rng, split_by_group

QUESTIONS = {
    "machine": "Which machine is the note about? Give its name and number.",
    "reason": "What was the reason for the stop?",
    "minutes": "How many minutes was the machine down?",
    "part": "Which part number is mentioned?",
    "time": "At what time did the machine stop?",
}


def generate(seed, ctx):
    rng = Rng(seed)
    split = split_by_group(list(A.MACHINES), rng, test_fraction=0.5)
    rows = []
    counts = {"dev": 0, "test": 0}
    want = {"dev": 24, "test": 36}
    while counts["dev"] < want["dev"] or counts["test"] < want["test"]:
        text, facts = A.operator_note(rng)
        s = split[facts["machine"]]
        if counts[s] >= want[s]:
            continue
        counts[s] += 1
        options = ["machine", "reason"] + [k for k in ("minutes", "part") if k in facts] + (["time"] if "hh" in facts else [])
        key = rng.choice(options)
        answers = {
            "machine": [f"{facts['machine']} {facts['n']}"],
            "reason": [facts["reason"]],
            "minutes": [facts.get("minutes", ""), f"{facts.get('minutes', '')} minutes"],
            "part": [facts.get("part", ""), f"part {facts.get('part', '')}"],
            "time": [f"{facts.get('hh', '')} {facts.get('mm', '')}", f"{facts.get('hh', '')}:{facts.get('mm', '')}"],
        }[key]
        speech = [0.0] * int(0.2 * A.RATE) + ctx.speak(text, A.RATE) + [0.0] * int(0.2 * A.RATE)
        mixed = A.mix_at_snr(speech, A.shop_noise(rng, len(speech)), rng.uniform(10, 20))
        iid = f"att-{s}-{counts[s]:03d}"
        rows.append(
            {
                "id": iid,
                "split": s,
                "group": facts["machine"],
                "input": {"audio": ctx.wav(f"media/{iid}.wav", mixed, A.RATE), "question": QUESTIONS[key]},
                "reference": {"answers": answers, "field": key},
            }
        )
    return rows
