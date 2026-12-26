"""First setting: the first number and unit that appears in the procedure's steps."""

import re

NAME = "first-setting"
_STEP_NUMBER = re.compile(r"(?m)^\d+\.\s+")
_VALUE = re.compile(r"\b(\d+(?:\.\d+)?)\s+([A-Za-z%]+(?:/[A-Za-z]+)?)")


def make(dev_items, ctx):
    def predict(item, out_dir):
        m = _VALUE.search(_STEP_NUMBER.sub("", item.input["procedure"]))
        return {"answer": f"{m.group(1)} {m.group(2)}" if m else ""}

    return predict
